"""Split an H.264 Annex-B elementary stream into access units.

The encoder is asked to emit an access unit delimiter (AUD, NAL type 9) before
every picture (`-aud 1`). Each yielded access unit starts with its AUD and
keeps every following NAL (SPS/PPS on keyframes, then the slice) - a complete,
standard Annex-B access unit the goggles' hardware decoder accepts.

Approach adapted from Ammaar-Alam/goggles-bridge goggles_bridge/annexb.py
(GPL-3.0); here the AUD is kept, not stripped.
"""
import re
import threading
import time

_AUD = re.compile(rb'\x00\x00\x00\x01\x09|\x00\x00\x01\x09')
_START = re.compile(rb'\x00\x00\x00\x01|\x00\x00\x01')


def nal_types(au):
    """Return the list of NAL unit types in an access unit."""
    types = []
    for m in _START.finditer(au):
        i = m.end()
        if i < len(au):
            types.append(au[i] & 0x1F)
    return types


def strip_filler(au):
    """Remove filler NAL units (type 12) with their start codes; other bytes stay identical.

    NVENC CBR pads pictures with filler NALs (80 % of sent bytes in the recon); the decoder
    does not need them. Returns (stripped_au, bytes_removed).
    """
    starts = [(m.start(), m.end()) for m in _START.finditer(au)]
    if not starts:
        return au, 0
    out = bytearray()
    removed = 0
    for k, (a, e) in enumerate(starts):
        b = starts[k + 1][0] if k + 1 < len(starts) else len(au)
        if e < len(au) and (au[e] & 0x1F) == 12:
            removed += b - a
        else:
            out += au[a:b]
    if not removed:
        return au, 0
    return bytes(out), removed


class PtsClock:
    """Microsecond pts that is strictly increasing (perf_counter, not the 15.6 ms monotonic tick)."""

    def __init__(self):
        self.last = -1

    def next(self):
        t = time.perf_counter_ns() // 1000
        if t <= self.last:
            t = self.last + 1
        self.last = t
        return t

    def at(self, t_us):
        """pts for a given time in microseconds (a capture time in 1 ms FLV steps): kept unique and
        strictly increasing, so two pictures stamped in the same millisecond never share a pts."""
        t = int(t_us)
        if t <= self.last:
            t = self.last + 1
        self.last = t
        return t


def is_idr(au):
    """True if the access unit holds an IDR picture (NAL type 5)."""
    return 5 in nal_types(au)


SIZE_TAG = 'SGLAU'
SIZE_FORMAT = SIZE_TAG + ' {n} {size}'      # ffmpeg -stats_enc_post_fmt: packet index and size, one line each
_SIZE_LINE = re.compile(rb'^SGLAU (\d+) (\d+)\s*$')
SIZE_CALIBRATE = 30     # pictures cut at the next AUD whose announced size must match before sizes cut alone


def size_line(raw):
    """(n, size) from one stderr line written by -stats_enc_post with SIZE_FORMAT, else None."""
    m = _SIZE_LINE.match(raw.strip() if isinstance(raw, bytes) else raw.strip().encode('ascii', 'replace'))
    return (int(m.group(1)), int(m.group(2))) if m else None


class SizeLines:
    """Packet sizes from ffmpeg's stderr to the splitter; lines that come before `attach` wait here."""

    def __init__(self):
        self.lock = threading.Lock()
        self.waiting = []
        self.fn = None

    def line(self, raw):
        """True if the line was a size line (taken here, not an error line)."""
        item = size_line(raw)
        if item is None:
            return False
        with self.lock:
            if self.fn is None:
                self.waiting.append(item)
            else:
                self.fn(*item)
        return True

    def attach(self, fn):
        with self.lock:
            for item in self.waiting:
                fn(*item)
            self.waiting = []
            self.fn = fn


def _prefix_of_aud(tail):
    """True if `tail` (shorter than an AUD start) can still become b'\\0\\0\\0\\1\\x09' or b'\\0\\0\\1\\x09'."""
    return any(p.startswith(bytes(tail)) for p in (b'\x00\x00\x00\x01\x09', b'\x00\x00\x01\x09'))


class AccessUnitSplitter:
    """Feed raw encoder bytes, get back whole access units.

    Default: an access unit is cut when the next AUD arrives, so each picture waits for the next one.

    sized=True (lane L2b): ffmpeg also prints each encoded packet's size (``-stats_enc_post`` with
    SIZE_FORMAT, see ``announce``). A picture then leaves the moment its last byte is here. Proof of
    completeness: the size is the encoder's own packet length, and the raw h264 muxer writes exactly
    the packet's bytes. Guards: the first SIZE_CALIBRATE pictures are cut at the next AUD as before and
    each one's length must equal its announced size; every size cut must start with an AUD, hold no
    other AUD and be followed by an AUD (or by bytes that can still become one); indices must come
    1, 2, 3 ... Any miss switches this splitter back to the AUD cut for good (``note`` says why once).
    A picture whose size has not arrived yet still leaves at the next AUD, so a late size line never
    holds a picture longer than before.
    """

    def __init__(self, max_au_bytes=4 * 1024 * 1024, sized=False, calibrate=SIZE_CALIBRATE, note=None):
        self.max = max_au_bytes
        self.buf = bytearray()
        self.lock = threading.Lock()
        self.mode = ('sized' if calibrate <= 0 else 'calibrate') if sized else 'aud'
        self.calibrate = calibrate
        self.matched = 0            # AUD-cut pictures whose size matched
        self.out_n = 0              # pictures handed on (index of the picture at the head of buf)
        self.next_size = 0          # index the next size line must carry
        self.known = {}             # index -> announced size, picture not handed on yet
        self.cuts = {}              # index -> length of an AUD-cut picture whose size has not come yet
        self.early = 0              # pictures handed on by their size
        self.note = note
        self.why = ''

    def _off(self, why):
        if self.mode != 'aud':
            self.mode = 'aud'
            self.known.clear()
            self.cuts.clear()
            self.why = why
            if self.note is not None:
                self.note('Picture hand-over: back to the next-AUD cut (%s).' % why)

    def _check(self, n, length):
        """An AUD-cut picture n of `length` bytes against its announced size."""
        if self.mode == 'aud':
            return
        if n not in self.known:
            self.cuts[n] = length
            return
        size = self.known.pop(n)
        if size != length:
            self._off('picture %d: %d bytes, encoder said %d' % (n, length, size))
            return
        self.matched += 1
        if self.mode == 'calibrate' and self.matched >= self.calibrate:
            self.mode = 'sized'

    def announce(self, n, size):
        """Packet n of the encoder had `size` bytes. Returns the pictures this completes."""
        with self.lock:
            if self.mode == 'aud':
                return []
            if n != self.next_size or size <= 0:
                self._off('size line %d where %d was due' % (n, self.next_size))
                return []
            self.next_size += 1
            if n in self.cuts:
                length = self.cuts.pop(n)
                self.known[n] = size
                self._check(n, length)
                return []
            if n < self.out_n:          # cut before its size came and already checked: cannot happen
                self._off('size line %d after its picture' % n)
                return []
            self.known[n] = size
            return self._split()

    def _sized_cut(self):
        """The head picture by its announced size, or None (not all here, unknown, or refused)."""
        size = self.known.get(self.out_n)
        if size is None or self.mode != 'sized':
            return None
        head = _AUD.match(self.buf)
        if head is None and len(self.buf) < 5 and _prefix_of_aud(self.buf):
            return None                 # its first bytes are not all here yet
        if head is None:
            self._off('picture %d does not start with an AUD' % self.out_n)
            return None
        inner = _AUD.search(self.buf, head.end(), min(len(self.buf), size + 4))
        if inner is not None and inner.start() < size:
            self._off('picture %d: an AUD inside its %d bytes' % (self.out_n, size))
            return None
        if len(self.buf) < size:
            return None
        rest = self.buf[size:size + 5]
        tail = bytes(self.buf[max(0, size - 3):size])
        if len(rest) < 5 and (tail.endswith(b'\x00') or tail.endswith(b'\x00\x00\x01')):
            return None     # a NAL never ends in 00 or 00 00 01: maybe the next start code; wait for its bytes
        if len(rest) >= 5 and not _AUD.match(rest):
            self._off('picture %d: no AUD after its %d bytes' % (self.out_n, size))
            return None
        if 0 < len(rest) < 5 and not _prefix_of_aud(rest) and not _AUD.match(rest):
            self._off('picture %d: no AUD after its %d bytes' % (self.out_n, size))
            return None
        if size > self.max:
            raise ValueError('access unit exceeds %d bytes' % self.max)
        au = bytes(self.buf[:size])
        del self.buf[:size]
        del self.known[self.out_n]
        self.out_n += 1
        self.early += 1
        return au

    def feed(self, data):
        with self.lock:
            self.buf.extend(data)
            return self._split()

    def _split(self):
        units = []
        while True:
            before = len(units)
            while self.mode == 'sized' and (self.out_n or _AUD.match(self.buf)):
                au = self._sized_cut()
                if au is None:
                    break
                units.append(au)
            units += self._aud_split()
            # the AUD cut may have ended the calibration: then the picture now at the head goes by size
            if self.mode != 'sized' or len(units) == before:
                return units

    def _aud_split(self):
        starts = [m.start() for m in _AUD.finditer(self.buf)]
        units = []
        if not starts:
            if len(self.buf) > self.max:
                raise ValueError('no AUD found; is -aud 1 set?')
            return units
        # bytes before the first AUD cannot start an AU; drop them
        if starts[0] > 0:
            if self.mode != 'aud' and self.out_n > 0:
                self._off('%d bytes between pictures' % starts[0])
            del self.buf[:starts[0]]
            starts = [s - starts[0] for s in starts]
        for a, b in zip(starts, starts[1:]):
            au = bytes(self.buf[a:b])
            if len(au) > self.max:
                raise ValueError('access unit exceeds %d bytes' % self.max)
            units.append(au)
            self._check(self.out_n, len(au))
            self.out_n += 1
        # keep the last (possibly incomplete) AU in the buffer
        if len(starts) > 1:
            del self.buf[:starts[-1]]
        return units

    def flush(self):
        with self.lock:
            if self.buf and _AUD.match(self.buf):
                au = bytes(self.buf)
                self.buf.clear()
                self.out_n += 1
                return [au]
            self.buf.clear()
            return []
