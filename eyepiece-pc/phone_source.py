"""Receive a phone's H.264 stream over the local network and check it for the goggles (#287).

The phone app (shramko-goggles-link-mobile, M4) sends its screen as H.264 Annex-B, one
access unit per frame split at an AUD (the mobile plan's stream format, and the same
framing the Eyepiece sender already produces). This is the PC side of #287: it pairs with
the phone on the local network, takes that stream, and checks every access unit against
the encoder requirements the goggles' hardware decoder needs (docs/ARCHITECTURE.md
"Encoder requirements"). A stream that meets them is passed to the Eyepiece sender
unchanged - no re-encode; one that does not is refused with a clear message and never
sent as is.

Wire format (TCP, the phone connects out to this listener):
  1. the pairing code, one ASCII line ending in "\\n" - shared with the phone app, so a
     stray device on the network that does not know it is dropped before any video;
  2. the H.264 Annex-B elementary stream.
annexb.AccessUnitSplitter cuts the stream into access units at the AUDs, exactly as it
does for the encoder's own output, so the check below sees the same picture boundaries.

Two layers of check run on the stream, both against docs/ARCHITECTURE.md "Encoder
requirements". :func:`check_access_unit` is the per-picture layer: an access unit must open
with an AUD, hold exactly one slice, and a keyframe (IDR) must carry its SPS. :class:`StreamGate`
(#287 step 3) is the layer above it, reading the whole stream: the SPS must say exactly
1920x1080 with at most 2 reference frames, the PPS must leave one active reference picture
per frame, no slice may be a B-frame, and the stream must open with a keyframe and repeat one
about every second at the rate the phone sends at. A stream failing any of it is refused with
a clear message and none of its pictures go out. The bit reading follows the SPS/PPS parser in
tests/test_x264_stream.py (the same Exp-Golomb reader over the RBSP).

The gate is closed by default (review 39, F2): an SPS, a PPS or a slice header it cannot read, a
slice whose PPS the stream has not sent, or a PPS whose SPS it has not sent stops the stream. A
picture the gate could not check never goes to the goggles. Every SPS and PPS in the stream is
checked, not only the first of an access unit.

Before the pairing code is checked the connection gets little (review 39, F1): at most
PAIRING_MAX_BYTES for the pairing line, PAIRING_TIMEOUT_S for all of it, read once without
rescanning; the listener waits ACCEPT_TIMEOUT_S for the phone and the stream may fall silent for
RECV_TIMEOUT_S at most.
"""
import hmac
import ipaddress
import socket
import time

from annexb import AccessUnitSplitter, is_idr, nal_types, vcl_count

PAIRING_MAX_BYTES = 4096      # the pairing line before its "\n"; a longer one closes the connection
PAIRING_TIMEOUT_S = 10.0      # the whole pairing line must arrive within this, however it trickles in
RECV_TIMEOUT_S = 30.0         # a paired phone that sends nothing for this long ends the stream
ACCEPT_TIMEOUT_S = 300.0      # the listener waits this long for the phone to connect, then gives up
PHONE_FPS_RANGE = (10, 100)   # --phone-fps: the rates the PC already announces to the goggles (10..100)


def check_listen_address(addr):
    """The address the phone listener binds to, checked: loopback or a local-network IPv4 address.

    Review 39 F3: the listener used to bind every interface (0.0.0.0), VPN and public ones too. It
    now listens only on the address the user gives (--phone-bind, default 127.0.0.1); 0.0.0.0 and
    public addresses are refused with a message. Returns the normalised address.
    """
    try:
        ip = ipaddress.IPv4Address(str(addr).strip())
    except ValueError:
        raise PhoneStreamError('--phone-bind %r is not an IPv4 address; give the PC\'s own '
                               'local-network address (e.g. 192.168.1.20) or 127.0.0.1' % (addr,))
    if ip.is_unspecified:
        raise PhoneStreamError('--phone-bind 0.0.0.0 would listen on every network, VPN and public '
                               'ones too; give the PC\'s own local-network address instead')
    if not (ip.is_loopback or ip.is_private or ip.is_link_local):
        raise PhoneStreamError('--phone-bind %s is not a local-network address; the phone listener '
                               'stays on the local network' % ip)
    return str(ip)


def mask_ip(addr):
    """An IPv4 address for the log with its last octet hidden (192.168.1.x); loopback stays as is."""
    try:
        ip = ipaddress.IPv4Address(str(addr))
    except ValueError:
        return 'an address that is not IPv4'
    if ip.is_loopback:
        return str(ip)
    return '.'.join(str(ip).split('.')[:3] + ['x'])


def check_access_unit(au):
    """Check one access unit against the per-picture encoder requirements.

    Returns ``(ok, reason)``; ``reason`` is "" when ``ok``. This is the check the sender
    runs on every picture before it lets the phone's stream through to the goggles: a
    picture that fails is refused, never forwarded. It covers what an access unit shows
    on its own (docs/ARCHITECTURE.md "Encoder requirements"): it must open with an access
    unit delimiter, hold exactly one slice (the goggles' decoder takes one slice per
    frame), and a keyframe must carry its SPS so the decoder can start from it.
    """
    types = nal_types(au)
    if not types:
        return False, 'empty access unit'
    if types[0] != 9:
        return False, 'access unit does not start with an AUD (NAL 9)'
    slices = vcl_count(au)
    if slices == 0:
        return False, 'access unit holds no slice'
    if slices > 1:
        return False, '%d slices in one frame, the goggles decoder takes one slice per frame' % slices
    if is_idr(au) and 7 not in types:
        return False, 'keyframe (IDR) carries no SPS (NAL 7)'
    if is_idr(au) and 8 not in types:
        return False, 'keyframe (IDR) carries no PPS (NAL 8)'
    return True, ''


class PhoneStreamError(Exception):
    """The phone's stream is not what the goggles' decoder takes; the message is the reason."""


def _set_timeout(conn, seconds):
    """conn.settimeout(seconds) when the connection has one (a test's fake phone may not)."""
    settimeout = getattr(conn, 'settimeout', None)
    if settimeout is not None:
        settimeout(seconds)


# --- #287 step 3: what the SPS, the PPS and the whole stream must say -------------------------
#
# check_access_unit covers what one access unit shows on its own. The goggles' hardware decoder
# needs more than that (docs/ARCHITECTURE.md "Encoder requirements"): exactly 1080p (the panel
# has no scaler), one reference picture per frame, no B-frames, and a keyframe about every
# second. These read the SPS and the PPS out of the stream and watch the stream as a whole, so a
# phone that sends a plausible-but-wrong stream is refused before any of its pictures reach the
# goggles. The measured NVENC stream the goggles decode every day is the bar: 1 active reference
# in every PPS and slice, max_num_ref_frames at most 2, -bf 0.


class _Bits:
    """A minimal Exp-Golomb bit reader over one NAL's RBSP (as tests/test_x264_stream.py uses)."""

    def __init__(self, data):
        self.data = data
        self.pos = 0

    def u(self, n):
        v = 0
        for _ in range(n):
            byte = self.data[self.pos >> 3]
            v = (v << 1) | ((byte >> (7 - (self.pos & 7))) & 1)
            self.pos += 1
        return v

    def ue(self):
        zeros = 0
        while self.u(1) == 0:
            zeros += 1
            if zeros > 31:
                raise ValueError('Exp-Golomb code overlong')
        return (1 << zeros) - 1 + self.u(zeros)

    def se(self):
        k = self.ue()
        return (k + 1) // 2 if k & 1 else -(k // 2)


def _rbsp_nals(au):
    """[(nal_type, rbsp), ...] of one access unit: split at the start codes, drop the 1-byte NAL
    header, and remove the emulation-prevention bytes (00 00 03 -> 00 00, H.264 7.4.1)."""
    out = []
    for part in au.replace(b'\x00\x00\x00\x01', b'\x00\x00\x01').split(b'\x00\x00\x01'):
        part = part.rstrip(b'\x00')
        if len(part) < 2:
            continue
        out.append((part[0] & 0x1F, part[1:].replace(b'\x00\x00\x03', b'\x00\x00')))
    return out


def _skip_scaling_list(b, size):
    """Read past one scaling_list() of an SPS (H.264 7.3.2.1.1.1): delta_scale values until done."""
    last = nxt = 8
    for _ in range(size):
        if nxt != 0:
            nxt = (last + b.se() + 256) % 256
        if nxt != 0:
            last = nxt


def _sps_limits(rbsp):
    """(sps_id, width, height, max_num_ref_frames, fps) of an SPS RBSP (H.264 7.3.2.1.1, VUI E.1.1).

    width/height are the displayed size: a 1080p stream is coded 1920x1088 and cropped to 1080,
    so the frame-cropping offsets (in 2-pixel units) come off. fps is the VUI timing - time_scale
    over twice num_units_in_tick, the rate x264 and MediaCodec both write - or None when the
    stream carries no timing. Scaling lists (a valid High-profile SPS) are read past. Raises
    IndexError/ValueError on an SPS too short or too malformed to read; the gate then refuses the
    stream (closed by default, review 39 F2).
    """
    b = _Bits(rbsp)
    profile = b.u(8)
    b.u(16)                       # the 6 constraint flags + 2 reserved bits, then level_idc
    sps_id = b.ue()               # seq_parameter_set_id
    if sps_id > 31:
        raise ValueError('seq_parameter_set_id %d out of range' % sps_id)
    if profile in (100, 110, 122, 244, 44, 83, 86, 118, 128, 138, 139, 134, 135):
        chroma = b.ue()           # chroma_format_idc
        if chroma == 3:           # 4:4:4: separate_colour_plane_flag
            b.u(1)
        b.ue()                    # bit_depth_luma_minus8
        b.ue()                    # bit_depth_chroma_minus8
        b.u(1)                    # qpprime_y_zero_transform_bypass_flag
        if b.u(1):                # seq_scaling_matrix_present_flag
            for i in range(12 if chroma == 3 else 8):
                if b.u(1):        # seq_scaling_list_present_flag[i]
                    _skip_scaling_list(b, 16 if i < 6 else 64)
    b.ue()                        # log2_max_frame_num_minus4
    poc_type = b.ue()
    if poc_type == 0:
        b.ue()                    # log2_max_pic_order_cnt_lsb_minus4
    elif poc_type == 1:
        b.u(1)                    # delta_pic_order_always_zero_flag
        b.se()                    # offset_for_non_ref_pic
        b.se()                    # offset_for_top_to_bottom_field
        for _ in range(b.ue()):   # num_ref_frames_in_cycle_minus1
            b.se()
    max_ref = b.ue()              # max_num_ref_frames
    b.u(1)                        # gaps_in_frame_num_value_allowed_flag
    w_mbs = b.ue() + 1            # pic_width_in_mbs_minus1
    h_map = b.ue() + 1            # pic_height_in_map_units_minus1
    frame_mbs_only = b.u(1)
    if not frame_mbs_only:
        b.u(1)                    # mb_adaptive_frame_field_flag
    b.u(1)                        # direct_8x8_inference_flag
    crop_l = crop_r = crop_t = crop_b = 0
    if b.u(1):                    # frame_cropping_flag
        crop_l = b.ue()
        crop_r = b.ue()
        crop_t = b.ue()
        crop_b = b.ue()
    rows = 2 - frame_mbs_only     # an interlaced stream codes two fields per frame
    width = w_mbs * 16 - (crop_l + crop_r) * 2
    height = h_map * 16 * rows - (crop_t + crop_b) * 2 * rows
    fps = None
    if b.u(1):                    # vui_parameters_present_flag
        if b.u(1):                # aspect_ratio_info_present_flag
            # aspect_ratio_idc: the spec writes ue(v), but every real encoder and FFmpeg's own
            # CBS read a fixed 8 bits here (x264's "00000001" for idc 1); reading it as Exp-Golomb
            # desynchronises the rest of the VUI. 8 bits it is.
            if b.u(8) == 255:     # aspect_ratio_idc == extended_SAR
                b.u(16)           # sar_width
                b.u(16)           # sar_height
        if b.u(1):                # overscan_info_present_flag
            b.u(1)                # overscan_appropriate_flag
        if b.u(1):                # video_signal_type_present_flag
            b.u(3)                # video_format
            b.u(1)                # video_full_range_flag
            if b.u(1):            # colour_description_present_flag
                b.u(24)           # colour_primaries, transfer_characteristics, matrix_coefficients
        if b.u(1):                # chroma_loc_info_present_flag
            b.ue()                # chroma_sample_loc_type_top_field
            b.ue()                # chroma_sample_loc_type_bottom_field
        if b.u(1):                # timing_info_present_flag
            nut = b.u(32)         # num_units_in_tick (fixed 32-bit, spec + CBS agree)
            scale = b.u(32)       # time_scale
            b.u(1)                # fixed_frame_rate_flag
            if nut and scale:
                fps = scale / (2.0 * nut)
    return sps_id, width, height, max_ref, fps


def _pps_fields(rbsp):
    """(pps_id, sps_id, num_ref_idx_l0_default_active_minus1) of a PPS RBSP (H.264 7.3.2.2): the
    last is how many reference pictures a frame uses unless a slice overrides it, 0 meaning one
    reference picture per frame."""
    b = _Bits(rbsp)
    pps_id = b.ue()               # pic_parameter_set_id
    sps_id = b.ue()               # seq_parameter_set_id
    b.u(1)                        # entropy_coding_mode_flag
    b.u(1)                        # bottom_field_pic_order_in_frame_present_flag
    if b.ue() != 0:               # num_slice_groups_minus1: the check needs no slice groups
        raise ValueError('slice groups in the PPS: not handled')
    return pps_id, sps_id, b.ue()  # num_ref_idx_l0_default_active_minus1


def _slice_fields(rbsp):
    """(slice_type, pps_id) of a slice header RBSP (H.264 7.3.3); slice_type raw: 1 and 6 are B."""
    b = _Bits(rbsp)
    b.ue()                        # first_mb_in_slice
    st = b.ue()                   # slice_type
    if st > 9:
        raise ValueError('slice_type %d out of range' % st)
    return st, b.ue()             # pic_parameter_set_id


class StreamGate:
    """The #287 step 3 checks over a whole phone stream, on top of the per-picture layer.

    Feed it access units in order with :meth:`check`; the first one that breaks an encoder
    requirement raises :class:`PhoneStreamError`, so the caller refuses the stream and sends none
    of its pictures. ``expected_fps`` is the rate the phone app sends at (--phone-fps): it turns
    "a keyframe every second" into a picture count and is itself held to the 100 fps the goggles
    decode. When the stream writes its own rate into the SPS VUI, that rate is used and held to
    the same cap. A stream that opens without a keyframe, or then goes more than a second without
    one, is refused too - the decoder has nothing to start from and falls behind.
    """

    def __init__(self, expected_fps=30):
        self.expected_fps = expected_fps
        self.fps = None            # the stream's own rate, once its SPS has been read
        self.seen_first = False
        self.since_key = 0
        self.sps_ids = set()       # the SPS ids the gate has read and passed
        self.pps_ids = set()       # the PPS ids the gate has read and passed

    def _rate(self):
        return self.fps if self.fps else self.expected_fps

    def _check_sps(self, rbsp):
        try:
            sps_id, w, h, max_ref, fps = _sps_limits(rbsp)
        except (IndexError, ValueError) as e:
            raise PhoneStreamError('the SPS cannot be read (%s); a stream the check cannot read is '
                                   'not sent to the goggles' % e)
        if (w, h) != (1920, 1080):
            raise PhoneStreamError('the phone stream is %dx%d; the goggles panel has no '
                                   'scaler and needs exactly 1920x1080' % (w, h))
        if max_ref > 2:
            raise PhoneStreamError('the SPS allows %d reference frames; the goggles '
                                   'decoder needs at most 2' % max_ref)
        if fps is not None:
            self.fps = fps
        self.sps_ids.add(sps_id)

    def _check_pps(self, rbsp):
        try:
            pps_id, sps_id, active = _pps_fields(rbsp)
        except (IndexError, ValueError) as e:
            raise PhoneStreamError('the PPS cannot be read (%s); a stream the check cannot read is '
                                   'not sent to the goggles' % e)
        if sps_id not in self.sps_ids:
            raise PhoneStreamError('the PPS refers to SPS %d, which the stream has not sent' % sps_id)
        if active != 0:
            raise PhoneStreamError('each frame uses %d reference pictures; the goggles '
                                   'need one reference picture per frame' % (active + 1))
        self.pps_ids.add(pps_id)

    def _check_slice(self, rbsp):
        try:
            st, pps_id = _slice_fields(rbsp)
        except (IndexError, ValueError) as e:
            raise PhoneStreamError('a slice header cannot be read (%s); the picture is not sent '
                                   'to the goggles' % e)
        if pps_id not in self.pps_ids:
            raise PhoneStreamError('a picture refers to PPS %d, which the stream has not sent; '
                                   'the picture is not sent to the goggles' % pps_id)
        if st % 5 == 1:
            raise PhoneStreamError('the stream holds a B-frame; the goggles decoder takes no '
                                   'B-frames')

    def check(self, au):
        if not self.seen_first:
            self.seen_first = True
            if not is_idr(au):
                raise PhoneStreamError('the phone stream does not start with a keyframe')
        # closed by default (review 39 F2): every SPS, PPS and slice header in the unit is read and
        # checked in stream order; one the gate cannot read, or a reference to a parameter set the
        # stream has not sent, stops the stream
        for t, rbsp in _rbsp_nals(au):
            if t == 7:
                self._check_sps(rbsp)
            elif t == 8:
                self._check_pps(rbsp)
            elif t in (1, 5):
                self._check_slice(rbsp)
        rate = self._rate()
        if rate > 100:
            raise PhoneStreamError('the phone stream runs at %.4g fps; the goggles decode at most '
                                   '100 fps' % rate)
        if is_idr(au):
            self.since_key = 0
        else:
            self.since_key += 1
            if self.since_key > int(self._rate()):
                raise PhoneStreamError('no keyframe for %d pictures; the goggles need one about '
                                       'every second' % self.since_key)


class PhoneReceiver:
    """Pairs with the phone on the local network, then yields its access units, each checked.

    ``pairing_code`` is the shared secret the phone app sends first. ``feed`` takes the raw
    bytes as they arrive and returns the whole access units they complete, each already
    checked by :func:`check_access_unit` and then by the :class:`StreamGate` (#287 step 3: the
    SPS/PPS and stream-level encoder requirements); the first one that fails raises
    :class:`PhoneStreamError`, so the caller refuses the stream and sends none of its
    pictures. ``expected_fps`` is the rate the phone sends at (--phone-fps), which the gate uses
    for the keyframe-interval limit. ``serve`` is the socket loop (pair from the connection,
    then yield); the sender integration drives it against the goggles' Eyepiece connection.
    :meth:`read_pairing` reads and checks the pairing line on its own, so the sender pairs the
    phone before it opens anything towards the goggles; ``serve`` then skips the pairing.
    """

    def __init__(self, pairing_code, max_au_bytes=4 * 1024 * 1024, expected_fps=30,
                 pairing_timeout=PAIRING_TIMEOUT_S, recv_timeout=RECV_TIMEOUT_S):
        self.pairing_code = pairing_code
        self.splitter = AccessUnitSplitter(max_au_bytes=max_au_bytes)
        self.paired = False
        self.gate = StreamGate(expected_fps=expected_fps)
        self.pairing_timeout = pairing_timeout
        self.recv_timeout = recv_timeout
        self._after_pairing = b''   # stream bytes that came in the same read as the pairing line

    def pair(self, line):
        """Validate the pairing-code line the phone sent before its stream (constant-time compare)."""
        got = line.split(b'\n', 1)[0].strip()
        if not hmac.compare_digest(got, str(self.pairing_code).encode('utf-8')):
            raise PhoneStreamError('pairing code mismatch')
        self.paired = True

    def read_pairing(self, conn):
        """Read the pairing line from a connected phone socket and check it (review 39 F1).

        At most PAIRING_MAX_BYTES before the "\\n" and ``pairing_timeout`` seconds for the whole
        line, however slowly it trickles in; each read is searched once, the buffer never again.
        Anything else raises :class:`PhoneStreamError` and the caller closes the connection. The
        stream bytes that came after the line are kept for :meth:`serve`.
        """
        deadline = time.monotonic() + self.pairing_timeout
        line = bytearray()
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                raise PhoneStreamError('no pairing code within %g s' % self.pairing_timeout)
            _set_timeout(conn, left)
            try:
                data = conn.recv(256)
            except socket.timeout:
                raise PhoneStreamError('no pairing code within %g s' % self.pairing_timeout)
            if not data:
                raise PhoneStreamError('connection closed before the pairing code')
            end = data.find(b'\n')
            if end < 0 and len(line) + len(data) <= PAIRING_MAX_BYTES:
                line += data
                continue
            if end < 0 or len(line) + end > PAIRING_MAX_BYTES:
                raise PhoneStreamError('the pairing line is longer than %d bytes; connection closed'
                                       % PAIRING_MAX_BYTES)
            line += data[:end]
            self._after_pairing = bytes(data[end + 1:])
            break
        self.pair(bytes(line))

    def _checked(self, aus):
        out = []
        for au in aus:
            ok, reason = check_access_unit(au)
            if not ok:
                raise PhoneStreamError(reason)
            self.gate.check(au)     # #287 step 3: the SPS/PPS and stream-level requirements
            out.append(au)
        return out

    def feed(self, data):
        """Raw stream bytes in -> the whole, checked access units they complete."""
        if not self.paired:
            raise PhoneStreamError('stream before the pairing code')
        return self._checked(self.splitter.feed(data))

    def flush(self):
        """End of stream: the last picture, checked."""
        return self._checked(self.splitter.flush())

    def serve(self, conn):
        """Pair from a connected phone socket (unless already paired), then yield its checked access units.

        A paired phone that sends nothing for ``recv_timeout`` seconds ends the stream with
        :class:`PhoneStreamError`.
        """
        if not self.paired:
            self.read_pairing(conn)
        buf, self._after_pairing = self._after_pairing, b''
        for au in self._checked(self.splitter.feed(buf)):
            yield au
        _set_timeout(conn, self.recv_timeout)
        while True:
            try:
                data = conn.recv(1 << 16)
            except socket.timeout:
                raise PhoneStreamError('the phone sent nothing for %g s' % self.recv_timeout)
            if not data:
                break
            for au in self._checked(self.splitter.feed(data)):
                yield au
        for au in self._checked(self.splitter.flush()):
            yield au