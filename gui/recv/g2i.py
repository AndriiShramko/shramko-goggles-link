"""Goggles 2 / Integra -> PC: the drone picture through a bridge that plays the phone, over the local network.

Part of Shramko Goggles Link (AGPL-3.0-or-later).

DJI Goggles 2 and DJI Goggles Integra give their live picture only to a phone app: the goggles are the USB host and
the phone the accessory (AOA 2.0, DJI Fly's LogicLink framing, video on channel 0x4A). Plugged into a PC they show a
RNDIS adapter (192.168.60.2), mass storage and vendor bulk interfaces, but no video on any port (dr00min/o3-usb-decoder,
MIT, Goggles 2 + O3, scanned and read on hardware; YStreamer issue #30, its maintainer: "Goggles 2 and Integra only
output in host mode over DUML, which is why the Pi is needed"). So a bridge plays the phone and serves the stream on
the network, and this source pulls it:

    YStreamer   Raspberry Pi 4 as the accessory (YLabs-FPV/YStreamer, GPL-3.0; "Supported" for Goggles 2 and
                Integra). RTSP rtsp://<pi>:554/stream is on by default; SRT listener on port 9000 (MPEG-TS) when the
                user turns it on. The goggles' H.264 is passed through, not re-encoded.
    SquirrelCast  Android app (closed, paid): RTSP when turned on in the app, the URL is shown there.

Only the drone's picture comes this way, with the OSD the goggles add to it; the goggles' own menus do not (the whole
screen needs root on these goggles, which nobody has published: docs/wip/181-recv-g2i.md, "Plan").

How: the program's own ffmpeg (the bundled build has RTSP and libsrt) connects to the bridge as a client, copies the
H.264 out (no re-encode) as Annex-B on a pipe, and AccessUnits cuts that into whole units for ReceiveSession, exactly
what UdpLiveSource gives it. Nothing is sent to the goggles. Nothing listens on this PC (no open port): RTSP and
SRT run as the caller. The address is checked before anything starts: only a private, link-local, Tailscale or
loopback IPv4 address, or a single-label `.local` name; the URL is built here from checked parts and ffmpeg is held
to the network protocols it needs (-protocol_whitelist), so a typed value can never make it open a file.
"""
import ipaddress
import queue
import re
import subprocess
import threading
import time

from gui.recv.source import Source

#: The bridge kinds this source speaks, as the caller.
KINDS = ('rtsp', 'srt')
DEFAULT_PORT = {'rtsp': 554, 'srt': 9000}
#: YStreamer's default RTSP path (settings/streaming.rs: path "/stream").
DEFAULT_PATH = '/stream'
#: The bridge address YStreamer announces over mDNS.
DEFAULT_HOST = 'ystreamer.local'

#: Where a bridge may be: the local network, a link-local cable, a Tailscale address (YStreamer supports it), this PC.
ALLOWED_NETWORKS = tuple(ipaddress.ip_network(n) for n in (
    '10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16', '169.254.0.0/16', '100.64.0.0/10', '127.0.0.0/8'))
_LOCAL_NAME = re.compile(r'^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.local$')
_PATH = re.compile(r'^/[A-Za-z0-9._~/-]{0,120}$')
#: "[tcp @ 0000022445d47780] Connection to ... failed" -> "tcp: Connection to ... failed"
_ADDRESS = re.compile(r'^\[([\w#/]+) @ (?:0x)?[0-9A-Fa-f]+\] ')

#: SRT receive latency asked for, microseconds (YStreamer's default latency is 200 ms; the larger side wins).
SRT_LATENCY_US = 200000
#: How long ffmpeg waits for the bridge before it gives up (then this source starts it again after RETRY_S).
CONNECT_TIMEOUT_S = 5
RETRY_S = 2.0
#: A unit whose last bytes are this old is complete: ffmpeg writes one access unit in a burst, the next one comes a
#: frame (16-33 ms) later. Handing it on now saves that frame of delay.
SETTLE_S = 0.008
#: More than this without a unit boundary is not H.264 from a bridge: drop it rather than grow without end.
MAX_UNIT = 8 * 1024 * 1024
READ_CHUNK = 256 * 1024
#: Units kept while the session is busy; older ones are dropped and counted.
QUEUE_UNITS = 240

#: The window's message keys this source adds to ReceiveApi's (gui/jsapi.py ReceiveApi): a setting that cannot be
#: used, and "waiting for the bridge" in place of the cable's "waiting for the picture" / "the picture stopped".
MSG_BAD = 'shell.rx_msg_bridge_bad'
MSG_WAITING = 'shell.rx_msg_bridge_waiting'
MESSAGES = (MSG_BAD, MSG_WAITING)
_CABLE_WAITING = ('shell.rx_msg_waiting_picture', 'shell.rx_msg_picture_stopped')

NAL_SLICE, NAL_IDR, NAL_SEI, NAL_SPS, NAL_PPS, NAL_AUD = 1, 5, 6, 7, 8, 9
_STARTS_UNIT = (NAL_SEI, NAL_SPS, NAL_PPS, NAL_AUD)


class BridgeError(ValueError):
    """A bridge setting that cannot be used; the message names which one."""


def check_host(host):
    """The bridge host, lower-cased, when it is a local address or a `.local` name; BridgeError otherwise."""
    text = str(host or '').strip().lower()
    if not text:
        raise BridgeError('the bridge address is empty')
    try:
        addr = ipaddress.ip_address(text)
    except ValueError:
        addr = None
    if addr is not None:
        if addr.version != 4 or not any(addr in net for net in ALLOWED_NETWORKS):
            raise BridgeError('the bridge must be on your local network: %s is not a local IPv4 address' % text)
        return str(addr)
    if text == 'localhost' or _LOCAL_NAME.match(text):
        return text
    raise BridgeError('the bridge address must be a local IPv4 address (for example 192.168.1.50) '
                      'or a .local name (for example ystreamer.local)')


def check_port(port, kind):
    if port in (None, ''):
        return DEFAULT_PORT[kind]
    if isinstance(port, bool):
        raise BridgeError('the port must be a number')
    try:
        value = int(str(port).strip())
    except ValueError:
        raise BridgeError('the port must be a number') from None
    if not 1 <= value <= 65535:
        raise BridgeError('the port must be between 1 and 65535')
    return value


def bridge_url(kind, host, port=None, path=None):
    """The URL ffmpeg opens, built from checked parts. BridgeError names the part that is wrong."""
    kind = str(kind or '').strip().lower()
    if kind not in KINDS:
        raise BridgeError('the bridge kind must be one of: %s' % ', '.join(KINDS))
    host = check_host(host)
    port = check_port(port, kind)
    if kind == 'rtsp':
        path = DEFAULT_PATH if path in (None, '') else str(path).strip()
        if not _PATH.match(path):
            raise BridgeError('the RTSP path must start with / and use only letters, digits and . _ ~ / -')
        return 'rtsp://%s:%d%s' % (host, port, path)
    return 'srt://%s:%d?mode=caller&latency=%d&connect_timeout=%d' % (host, port, SRT_LATENCY_US,
                                                                    CONNECT_TIMEOUT_S * 1000)


def settings_from(opts):
    """(kind, url) from the window's start options {'bridge': {'kind', 'host', 'port', 'path'}}; BridgeError."""
    raw = opts.get('bridge') if isinstance(opts, dict) else None
    raw = raw if isinstance(raw, dict) else {}
    kind = str(raw.get('kind') or 'rtsp').strip().lower()
    return kind, bridge_url(kind, raw.get('host') or DEFAULT_HOST, raw.get('port'), raw.get('path'))


def ffmpeg_command(ffmpeg, kind, url):
    """The bridge stream -> raw H.264 Annex-B on stdout, by stream copy, as soon as each picture arrives."""
    if kind == 'rtsp':
        net = ['-protocol_whitelist', 'rtsp,rtp,udp,tcp', '-rtsp_transport', 'tcp',
               '-timeout', str(CONNECT_TIMEOUT_S * 1000000)]
    elif kind == 'srt':
        net = ['-protocol_whitelist', 'srt']
    else:
        raise BridgeError('the bridge kind must be one of: %s' % ', '.join(KINDS))
    return [ffmpeg, '-hide_banner', '-loglevel', 'error', '-nostdin'] + net + [
        '-fflags', 'nobuffer', '-flags', 'low_delay', '-probesize', '1000000', '-analyzeduration', '1000000',
        '-i', url,
        '-map', '0:v:0', '-an', '-sn', '-dn', '-c:v', 'copy',
        # SPS/PPS in front of every keyframe: an RTSP bridge may send them only in its SDP, and both the preview
        # and the recording start at a keyframe. Annex-B input passes h264_mp4toannexb unchanged.
        '-bsf:v', 'h264_mp4toannexb,dump_extra=freq=keyframe',
        '-flush_packets', '1', '-f', 'h264', 'pipe:1']


def _nal_starts(data):
    """Where each NAL unit begins in Annex-B bytes: at its 3-byte start code, or one byte earlier for 00 00 00 01."""
    out, at = [], data.find(b'\x00\x00\x01')
    while at >= 0:
        begin = at - 1 if at > 0 and data[at - 1] == 0 and (not out or at - 1 > out[-1]) else at
        out.append(begin)
        at = data.find(b'\x00\x00\x01', at + 3)
    return out


class AccessUnits:
    """Annex-B bytes in, whole access units out, byte for byte (start codes kept, nothing reordered or lost after the
    first start code). A new unit begins at an AUD, SEI, SPS or PPS, or at a slice that starts at macroblock 0, once
    the current unit has a slice (H.264 7.4.1.2.3, the first-slice rule only).

    `settle()` hands on the unit in progress when its bytes stopped arriving (see SETTLE_S), taking the last NAL as
    whole. Should that NAL go on after all, the rest comes out as a unit of its own, so the byte stream downstream
    (preview, recording) stays exactly what ffmpeg wrote."""

    def __init__(self, max_unit=MAX_UNIT):
        self._buf = bytearray()        # bytes not in a unit yet: from the last NAL start on (or a continuation)
        self._unit = bytearray()
        self._has_slice = False
        self._synced = False           # a start code was seen
        self._open = False             # settle() took a NAL whose rest may still come
        self._max = max_unit
        self.dropped = 0

    def feed(self, data):
        """Whole units completed by these bytes (a list, often empty)."""
        out = []
        self._buf += data
        if not self._synced:
            starts = _nal_starts(self._buf)
            if not starts:
                del self._buf[:max(0, len(self._buf) - 3)]
                return out
            del self._buf[:starts[0]]
            self._synced = True
        starts = _nal_starts(self._buf)
        if self._open:
            head = starts[0] if starts else max(0, len(self._buf) - 3)
            if head:
                out.append(bytes(self._buf[:head]))     # the rest of the NAL settle() handed on early
                del self._buf[:head]
                starts = [s - head for s in starts]
            if not starts:
                return out
            self._open = False
        for begin, end in zip(starts, starts[1:]):
            self._add(bytes(self._buf[begin:end]), out)
        del self._buf[:starts[-1]]
        if len(self._buf) > self._max:                  # one NAL bigger than any picture: not H.264, start over
            self._buf.clear()
            self._synced = False
            self._drop_unit()
        return out

    def settle(self):
        """The picture in progress, now (a list: none, one, or two when the last NAL began a new picture). A last NAL
        that is a slice is taken as whole and goes out with its picture; any other last NAL (the next picture's
        AUD, SEI, SPS) waits for its slice. Nothing taken is ever held back, so a late rest of it can follow as is."""
        out = []
        if self._open:                  # still the rest of a NAL handed on earlier: pass it on as it is
            if self._buf:
                out.append(bytes(self._buf))
                self._buf.clear()
            return out
        if self._buf and self._is_slice(self._buf):
            self._add(bytes(self._buf), out)
            self._buf.clear()
            self._open = True
        if self._has_slice:
            out.append(bytes(self._unit))
            self._unit.clear()
            self._has_slice = False
        return out

    def flush(self):
        """At the end of the stream: everything still held, as units (the bytes are complete now)."""
        out = []
        if self._buf:
            if self._open:
                out.append(bytes(self._buf))
            else:
                self._add(bytes(self._buf), out)
            self._buf.clear()
        if self._unit:
            out.append(bytes(self._unit))
        self._unit.clear()
        self._has_slice = False
        self._open = False
        self._synced = False
        return out

    @staticmethod
    def _is_slice(nal):
        head = 4 if nal[:4] == b'\x00\x00\x00\x01' else 3
        return len(nal) > head and nal[head] & 0x1f in (NAL_SLICE, NAL_IDR)

    def _add(self, nal, out):
        head = 4 if nal[:4] == b'\x00\x00\x00\x01' else 3
        if len(nal) <= head:
            self._unit += nal
            return
        kind = nal[head] & 0x1f
        first_slice = kind in (NAL_SLICE, NAL_IDR) and len(nal) > head + 1 and nal[head + 1] & 0x80
        if self._has_slice and (kind in _STARTS_UNIT or first_slice):
            out.append(bytes(self._unit))
            self._unit.clear()
            self._has_slice = False
        self._unit += nal
        if kind in (NAL_SLICE, NAL_IDR):
            self._has_slice = True
        if len(self._unit) > self._max:
            self._drop_unit()

    def _drop_unit(self):
        if self._unit:
            self.dropped += 1
        self._unit.clear()
        self._has_slice = False


class BridgeSource(Source):
    """The Goggles 2 / Integra picture from a YStreamer or SquirrelCast bridge, through ffmpeg (stream copy).

    ready() is always True (the address was checked when this object was made, and there is no cable to wait for);
    the session then waits for the picture. Without ffmpeg open() fails, so the window says why. When ffmpeg stops (bridge off, Wi-Fi gone) it is started again after RETRY_S, and the
    session shows "waiting for the picture" meanwhile. `problem` is ffmpeg's last error line, `dropped` counts units
    lost (queue full or broken H.264)."""

    name = 'bridge'

    def __init__(self, kind, url, ffmpeg, popen=None, clock=time.monotonic):
        if kind not in KINDS:
            raise BridgeError('the bridge kind must be one of: %s' % ', '.join(KINDS))
        self.kind, self.url, self.ffmpeg = kind, url, ffmpeg
        self._popen = popen
        self._clock = clock
        self._lock = threading.Lock()
        self._proc = None
        self._units = None
        self._queue = None
        self._last_bytes = None
        self._reader = None
        self._next_try = 0.0
        self.problem = ''
        self.dropped = 0
        self.via = kind
        self.net = None

    @classmethod
    def from_options(cls, opts, ffmpeg, **kw):
        kind, url = settings_from(opts)
        return cls(kind, url, ffmpeg, **kw)

    def ready(self):
        return True

    def open(self):
        if not self.ffmpeg:
            raise OSError('ffmpeg was not found: the bridge picture needs it')
        self._spawn()

    def _spawn(self):
        self._stop_proc()
        units, q = AccessUnits(), queue.Queue(QUEUE_UNITS)
        try:
            proc = (self._popen or subprocess.Popen)(ffmpeg_command(self.ffmpeg, self.kind, self.url), stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        except OSError as error:
            self.problem = 'ffmpeg could not start: %s' % error
            self._next_try = self._clock() + RETRY_S
            return
        reader = threading.Thread(target=self._read_out, args=(proc, units, q), name='recv-bridge-read', daemon=True)
        with self._lock:
            self._proc, self._units, self._queue, self._last_bytes = proc, units, q, None
            self._reader = reader
        reader.start()
        threading.Thread(target=self._read_err, args=(proc,), name='recv-bridge-err', daemon=True).start()

    def _put(self, q, unit):
        try:
            q.put_nowait(unit)
        except queue.Full:
            self.dropped += 1

    def _read_out(self, proc, units, q):
        pipe = proc.stdout
        while True:
            try:
                data = pipe.read1(READ_CHUNK) if hasattr(pipe, 'read1') else pipe.read(READ_CHUNK)
            except (OSError, ValueError):
                break
            if not data:
                break
            with self._lock:
                if units is not self._units:
                    break
                before = units.dropped
                done = units.feed(data)
                self.dropped += units.dropped - before
                self._last_bytes = self._clock()
            for unit in done:
                self._put(q, unit)
        with self._lock:                # the stream ended: what is left is complete
            done = units.flush() if units is self._units else []
        for unit in done:
            self._put(q, unit)

    def _read_err(self, proc):
        """ffmpeg's first error line of this run: the cause (the lines after it only repeat that opening failed)."""
        said = False
        try:
            for line in proc.stderr:
                text = line.decode('utf-8', 'replace').strip() if isinstance(line, bytes) else str(line).strip()
                if text and not said:
                    self.problem = _ADDRESS.sub(r'\1: ', text)[:300]
                    said = True
        except (OSError, ValueError):
            pass

    def read(self):
        with self._lock:
            proc, q, units, reader = self._proc, self._queue, self._units, self._reader
        if proc is None:
            if self._clock() >= self._next_try:
                self._spawn()
            time.sleep(0.05)
            return None
        deadline = self._clock() + 0.25
        while True:
            try:
                return q.get(timeout=0.005)
            except queue.Empty:
                pass
            with self._lock:
                settled = []
                if units is self._units and self._last_bytes is not None \
                        and self._clock() - self._last_bytes >= SETTLE_S:
                    settled = units.settle()
                    self._last_bytes = None
            for unit in settled:
                self._put(q, unit)
            if settled:
                continue
            if proc.poll() is not None and not reader.is_alive() and q.empty():
                self._stop_proc()
                if not self.problem:
                    self.problem = 'the bridge stream ended (ffmpeg exit code %s)' % proc.returncode
                self._next_try = self._clock() + RETRY_S
                return None
            if self._clock() >= deadline:
                return None

    def restart(self):
        """The picture stopped: connect to the bridge again."""
        self._spawn()

    def _stop_proc(self):
        with self._lock:
            proc, self._proc, self._units, self._queue = self._proc, None, None, None
        if proc is None:
            return
        if proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(3)
            except (OSError, subprocess.TimeoutExpired):
                try:
                    proc.kill()
                    proc.wait(3)
                except (OSError, subprocess.TimeoutExpired):
                    pass
        if proc.poll() is None:
            return                      # closing a pipe another thread still reads would wait for that read
        for pipe in (proc.stdout, proc.stderr):
            try:
                pipe.close()
            except (OSError, AttributeError, ValueError):
                pass

    def close(self):
        self._stop_proc()


def wants_bridge(opts):
    """True when the window's start options pick the bridge ({'source': 'bridge', 'bridge': {...}})."""
    return isinstance(opts, dict) and opts.get('source') == 'bridge'


def make_source(opts, ffmpeg):
    """(source, None) for the bridge, or (None, (message key, detail)) saying why it cannot start."""
    if not ffmpeg:
        return None, ('shell.rx_msg_no_ffmpeg', 'the picture from a bridge needs ffmpeg')
    try:
        return BridgeSource.from_options(opts, ffmpeg), None
    except BridgeError as error:
        return None, (MSG_BAD, str(error))


def adjust_state(out, source):
    """ReceiveApi.state() while a bridge is the source: its own waiting message with ffmpeg's reason, and no USB
    network hint (there is no cable to set up)."""
    if not isinstance(source, BridgeSource):
        return out
    if out.get('message') in _CABLE_WAITING:
        out['message'], out['detail'] = MSG_WAITING, out.get('detail') or source.problem
    if out.get('phase') not in ('idle', 'error'):
        out['net'] = 'ready'
    return out
