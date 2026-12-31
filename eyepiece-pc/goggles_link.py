# SPDX-License-Identifier: AGPL-3.0-or-later
"""The sender's connection to the receiver in the goggles, whatever runs there.

Two receivers, one interface for eyepiece_pc.session():

- **eyepiece** (EP v1): the natartos Eyepiece bridge this program installs itself, TCP
  127.0.0.1:42420 through `adb forward` (ep_protocol.py). Unchanged.
- **tinkerglass** (protocol v4): the PC Display mod of tinkerglass, installed and managed from the
  tinkerglass web app or `./tg`. No ADB, no SELinux change, nothing written to the goggles: the
  bridge is started through the control link (control 1, `Launch pcdisplay -1`, as a tap in the
  goggles' menu starts it) and the stream goes over the goggles' USB video interface.

A TgLink looks like the socket session() used before (sendall, recv, settimeout, close), and
`TgProto` has ep_protocol's message functions, so the capture, encoder, guards, latency join,
opentrack and 360 code above it run unchanged. `TgReader` hands reader_loop the bridge's
messages as (EP v1 type, flags, parsed dict).
"""
import json
import socket
import threading
import time

import ep_protocol as ep
import tg_usb
import tg_wire as tg

TRANSPORTS = ('eyepiece', 'tinkerglass')       # chosen explicitly, never automatically
CLIENT_NAME = 'shramko-goggles-link'
BRIDGE_ENTRY = 'pcdisplay'
LAUNCH_READY_MS = 10000           # the web app's panel waits as long
HANDSHAKE_S = 5.0                 # Info, then the Configure acknowledgement
HELLO_S = 2.0
REQUEST_S = 5.0
QUIT_TIMEOUT_MS = 300
BACK_LINES = ('Back clicked', 'Back held')     # pcdisplay_bridge's log when Back on the goggles ends it


class TinkerglassError(OSError):
    """The tinkerglass path cannot stream; the text says why and what to do. `permanent`: a retry cannot
    change it (not installed, another protocol version, a stream the bridge refuses)."""

    def __init__(self, message, permanent=False):
        super().__init__(message)
        self.permanent = permanent

    def __str__(self):
        return self.args[0] if self.args else ''


_STATE = {'back': False, 'info': None, 'welcome': None, 'device': None, 'launched': False}
STATE_S = 2.0                     # bridge_state(): the Status request after a session


def back_pressed():
    """True once the last tinkerglass bridge said it ended on the goggles' Back button."""
    return _STATE['back']


def bridge_info():
    """The Info of the last tinkerglass bridge (version, panel size, decoder, capabilities) or None."""
    return _STATE['info']


def launch_sent():
    """True when the last open_tinkerglass() sent a Launch (the hello on control 1 was answered)."""
    return _STATE['launched']


def new_round():
    """The launcher's round starts: bridge_info() and launch_sent() then tell what this round's start did."""
    _STATE['info'], _STATE['launched'] = None, False


def bridge_state(client=None, timeout_s=STATE_S):
    """What tinkerglass' status (control 1) says of PC Display after a session ended (review 39 m1):
    'gone' - the control link answers and PC Display's app runs no more (it ended on the goggles: Back, or it stopped);
    'running' - it still runs (the video link was lost, not the app);
    None - no answer (cable, power, tinkerglass stopped), no status on this server, or no PC Display entry.
    Sends one GetStatus (read-only); never raises."""
    try:
        c = client or control()
        caps = (c.welcome or {}).get('capabilities') or []
        if c.welcome is not None and caps and 'status' not in caps:
            return None
        st = c.status(timeout_s=timeout_s)
    except Exception:  # noqa: BLE001 - no answer is an answer here
        return None
    for app in st.get('apps') or ():
        if app.get('entry') == BRIDGE_ENTRY:
            return 'running' if app.get('pid') else 'gone'
    return None


def perf_us():
    return time.perf_counter_ns() // 1000      # eyepiece_pc.perf_us: the PING/PONG clock


# ---------------------------------------------------------------------------------------------
# control link (control 1)
# ---------------------------------------------------------------------------------------------

LAUNCH_TEXT = {
    'NOT_INSTALLED': 'the PC Display mod is not installed on the goggles: install it from the tinkerglass web app',
    'NO_UI': 'the tinkerglass mods are not running on the goggles (start them from the tinkerglass web app)',
    'FAILED': 'PC Display did not start on the goggles',
    'TIMEOUT': 'PC Display started on the goggles but did not get ready in time',
}


class ControlClient:
    """tinkerglass' control link on control 1, the PC app's interface. One request at a time."""

    def __init__(self, client=CLIENT_NAME, opener=None):
        self.client = client
        self.opener = opener or (lambda: tg_usb.open_interface(tg_usb.PROTO_CONTROL1, device=_STATE['device']))
        self.pipe = None
        self.reader = tg.FrameReader()
        self.queue = []
        self.next_id = 1
        self.welcome = None
        self.lock = threading.Lock()

    def _next(self, deadline):
        while not self.queue:
            left = deadline - time.monotonic()
            if left <= 0:
                return None
            self.queue.extend(self.reader.feed(self.pipe.recv(int(min(left, 0.5) * 1000) or 1)))
        return tg.decode_server(self.queue.pop(0))

    def _connect(self):
        if self.pipe is not None:
            return
        if getattr(self, 'retired', False):   # A4 (07.12 intake): close_control() ended this client for good
            raise TinkerglassError('the control link was closed')
        self.pipe = self.opener()
        self.reader, self.queue = tg.FrameReader(), []
        try:
            try:
                self.pipe.send(tg.hello_frame(self.client), timeout_ms=int(HELLO_S * 1000))
            except tg_usb.UsbGone as e:
                # the USB mode is on but nothing serves the interface: the write never completes (core.link)
                raise TinkerglassError('the tinkerglass mods are not running on the goggles (start them from the '
                                       'tinkerglass web app); USB said: %s' % e) from e
            deadline = time.monotonic() + HELLO_S
            while True:                     # skip what was queued for an earlier client
                m = self._next(deadline)
                if m is None:
                    raise TinkerglassError('the goggles took the hello on control 1 but did not answer: are the '
                                           'tinkerglass mods running?')
                if m[0] == 'welcome':
                    if (m[1]['protocol'] or 0) > tg.PROTOCOL_V1:    # its main answers with its own number and hangs up
                        raise tg_usb.NewerTinkerglass(m[1]['version'])
                    self.welcome = m[1]
                    _STATE['welcome'] = m[1]
                    return
        except Exception:
            self.close()
            raise

    def request(self, build, timeout_s=REQUEST_S):
        """Send build(id) and return the matching Response dict. Reconnects once after a lost link."""
        with self.lock:
            for attempt in (1, 2):
                try:
                    self._connect()
                    rid = self.next_id
                    self.next_id = self.next_id % 0xFFFFFFFF + 1
                    self.pipe.send(build(rid))
                    deadline = time.monotonic() + timeout_s
                    while True:
                        m = self._next(deadline)
                        if m is None:
                            raise TinkerglassError('the goggles did not answer the request in time')
                        if m[0] == 'response' and m[1]['id'] == rid:
                            return m[1]
                except tg_usb.UsbGone:
                    self.close()
                    if attempt == 2:
                        raise

    def launch(self, entry, args=(), replace=True, ready_timeout_ms=LAUNCH_READY_MS):
        def frame(rid):
            _STATE['launched'] = True        # the hello was answered: this Launch goes out now (review 39 m2)
            return tg.launch_frame(rid, entry, list(args), replace, ready_timeout_ms)
        r = self.request(frame, timeout_s=ready_timeout_ms / 1000.0 + 6.0)
        if r['code'] not in (tg.CODE_OK, tg.CODE_ALREADY_RUNNING):
            why = LAUNCH_TEXT.get(r['code_name'], 'the goggles refused to start PC Display')
            raise TinkerglassError('%s (%s%s)' % (why, r['code_name'], ': ' + r['message'] if r['message'] else ''),
                                   permanent=r['code_name'] == 'NOT_INSTALLED')
        body = r['body'][1] if r['body'] and r['body'][0] == 'launch' else {'pid': 0, 'ready': False}
        return dict(body, code=r['code_name'])

    def status(self, timeout_s=REQUEST_S):
        r = self.request(tg.status_frame, timeout_s=timeout_s)
        if r['code'] != tg.CODE_OK or not r['body'] or r['body'][0] != 'status':
            raise TinkerglassError('status failed (%s)' % (r['message'] or r['code_name']))
        return r['body'][1]

    def read_file(self, path, length=tg.FILE_CHUNK, offset=0):
        """FileData dict (exists, size, offset, data), or None when the file is not there or not readable for the
        session. offset < 0 counts from the end ("the last 12 KiB": -12288)."""
        r = self.request(lambda rid: tg.read_file_frame(rid, path, offset, length), timeout_s=2.0)
        if r['code'] != tg.CODE_OK or not r['body'] or r['body'][0] != 'file' or not r['body'][1]['exists']:
            return None
        return r['body'][1]

    def close(self):
        if self.pipe is not None:
            try:
                self.pipe.close()
            except Exception:  # noqa: BLE001
                pass
            self.pipe = None


_CONTROL = {'client': None}
_CONTROL_LOCK = threading.Lock()


def control():
    """The process' one control-1 client (the stream's Launch and the health probe share it)."""
    with _CONTROL_LOCK:
        if _CONTROL['client'] is None:
            _CONTROL['client'] = ControlClient()
        return _CONTROL['client']


def close_control():
    with _CONTROL_LOCK:
        c, _CONTROL['client'] = _CONTROL['client'], None
    if c is not None:
        c.retired = True                 # a probe that still holds it never opens control 1 again (A4)
        c.close()


def use_device(device):
    """The goggles (tg_usb.TgDevice) that control 1 and the video interface are opened on from now on, as the
    launcher chose them for this round. None: tg_usb.choose() decides at each open, by the same one-device rule.
    Another device than before closes the control link, so nothing stays open on the previous one."""
    with _CONTROL_LOCK:
        changed = _STATE['device'] != device
        _STATE['device'] = device
    if changed:
        close_control()


def battery(status):
    """{'soc', 'charging', 'temp_c10'} from a Status' tgd JSON, or None (no pack report)."""
    try:
        b = json.loads(status.get('tgd') or '{}').get('battery')
    except ValueError:
        return None
    return b if isinstance(b, dict) and 'soc' in b else None


# ---------------------------------------------------------------------------------------------
# the stream
# ---------------------------------------------------------------------------------------------

class TgProto:
    """ep_protocol's message functions for a protocol v4 bridge (bytes for TgLink.sendall)."""

    EP_OP_RECENTER, EP_OP_QUIT, EP_OP_HEADTRACK = tg.OP_RECENTER, tg.OP_QUIT, tg.OP_HEADTRACK
    EP_CODEC_H264, EP_CODEC_HEVC = tg.CODEC_H264, tg.CODEC_HEVC
    HDR_SIZE = 4                 # the record's big-endian length (ep_protocol.HDR_SIZE is its 8-byte header)

    @staticmethod
    def stream_msg(width, height, fps, codec=tg.CODEC_H264):
        """Nothing: TgLink.open configured the stream and waited for its acknowledgement. Size and rate
        are not part of a v4 Configure (the panel size is derived on the goggles; the rate is the
        encoder's), and a new encoder starts with a keyframe, which is all the bridge needs."""
        return b''

    @staticmethod
    def video_msg(access_unit, pts_us, keyframe, codec=tg.CODEC_H264):
        return tg.video_msg(access_unit, pts_us, keyframe, codec)

    @staticmethod
    def ping_msg(t_pc_us):
        return tg.ping_msg(t_pc_us)

    @staticmethod
    def ctrl_msg(op, arg=None):
        return tg.control_msg(op, bool(arg))


_EP_TYPE = {'pose': ep.EP_POSE, 'pong': ep.EP_PONG, 'frame': ep.EP_FRAME, 'info': ep.EP_INFO}


class TgReader:
    """Bridge records -> (EP v1 type, 0, parsed dict) for eyepiece_pc.reader_loop (log: UTF-8 bytes)."""

    def __init__(self):
        self.records = tg.RecordReader()

    def feed(self, data):
        out = []
        for env in self.records.feed(data):
            kind, d = tg.decode(env)
            if kind in _EP_TYPE:
                if kind == 'info':
                    _STATE['info'] = d
                out.append((_EP_TYPE[kind], 0, d))
            elif kind == 'log':
                if any(b in d for b in BACK_LINES):
                    _STATE['back'] = True
                out.append((ep.EP_LOG, 0, d.encode('utf-8')))
            elif kind in ('configure_ack', 'ack') and d['status']:
                out.append((ep.EP_LOG, 0, ('bridge refused request %s (status %d)' % (d['id'], d['status'])).encode()))
        return out


class TgLink:
    """Socket-shaped connection to pcdisplay_bridge (protocol v4) over the USB video interface."""

    kind = 'tinkerglass'
    proto = TgProto

    def __init__(self, pipe, info, pending=b''):
        self.pipe = pipe
        self.info = info
        self.pending = pending           # bytes the handshake read past the acknowledgement
        self.timeout_ms = 500
        self.closed = False
        self.send_lock = threading.Lock()

    # -- what eyepiece_pc uses of a socket --
    def sendall(self, data):
        if not data:
            return
        with self.send_lock:             # one record per write: records must never interleave
            self.pipe.send(data)

    def recv(self, _n=65536):
        if self.pending:
            data, self.pending = self.pending, b''
            return data
        data = self.pipe.recv(self.timeout_ms)
        if not data:
            raise socket.timeout()
        return data

    def settimeout(self, t):
        self.timeout_ms = 500 if t is None else max(1, int(t * 1000))

    def setsockopt(self, *_a):
        pass

    def reader(self):
        return TgReader()

    def close(self):
        """Quit first: a `-1` bridge exits at once and the goggles' own screen comes back (without it, it
        would wait 5 s of silence). Each new session starts its own bridge."""
        if self.closed:
            return
        self.closed = True
        try:
            with self.send_lock:
                self.pipe.send(tg.control_msg(tg.OP_QUIT), timeout_ms=QUIT_TIMEOUT_MS)
        except Exception:  # noqa: BLE001 - the link may already be gone
            pass
        self.pipe.close()


INFO_NUMBERS = ('version', 'fb_w', 'fb_h', 'decoder', 'headtrack', 'flags')   # varints in an Info


def _handshake(pipe, codec, log):
    """Ping (opens the bridge's session) -> Info (protocol 4) -> Configure -> acknowledgement.
    Returns (info, bytes read past the acknowledgement)."""
    rr = tg.RecordReader()
    leftover = []
    info = status = None
    pipe.send(tg.ping_msg(perf_us()))
    last_ping = time.monotonic()
    deadline = time.monotonic() + HANDSHAKE_S
    while status is None:
        if time.monotonic() >= deadline:
            raise TinkerglassError('the PC Display bridge did not answer on the video interface'
                                   if info is None else 'the PC Display bridge did not acknowledge the stream')
        if time.monotonic() - last_ping >= 1.0:         # the bridge drops a client silent for 5 s
            pipe.send(tg.ping_msg(perf_us()))
            last_ping = time.monotonic()
        for env in rr.feed(pipe.recv(200)):
            kind, d = tg.decode(env)
            if kind == 'info' and info is None:
                info = d
                if not all(isinstance(d[k], int) for k in INFO_NUMBERS):    # review 39 m5: never a TypeError
                    raise TinkerglassError('the PC Display bridge sent an Info this program cannot read: update '
                                           'tinkerglass from its web app', permanent=True)
                if d['version'] != tg.EP_VERSION:
                    raise TinkerglassError('the PC Display bridge on the goggles speaks protocol %d, this program %d: '
                                           'update tinkerglass from its web app' % (d['version'], tg.EP_VERSION),
                                           permanent=True)
                if not d['decoder']:
                    log('tinkerglass: the bridge has no video decoder (started with -V or -N)')
                pipe.send(tg.configure_msg(1, codec))
            elif kind == 'configure_ack' and d['id'] == '1':
                status = d['status']
            else:
                leftover.append(env)
    if status != tg.CONFIGURE_READY:
        raise TinkerglassError(tg.CONFIGURE_TEXT.get(status, 'the bridge refused the stream (status %d)' % status),
                               permanent=status in (tg.CONFIGURE_INVALID, tg.CONFIGURE_UNSUPPORTED))
    pending = b''.join(tg.record(e) for e in leftover) + bytes(rr.buf)
    return info, pending


def open_tinkerglass(log=print, codec=tg.CODEC_H264):
    """Start PC Display's bridge on the goggles and return a configured TgLink.

    TG_PIPE_TCP=127.0.0.1:port connects to a bridge on this PC instead (host tests: `pcdisplay_bridge -p`); any
    other host is refused for good."""
    _STATE['back'], _STATE['info'], _STATE['launched'] = False, None, False
    try:
        tcp = tg_usb.tcp_override()
    except tg_usb.TcpRefused as e:
        raise TinkerglassError(str(e), permanent=True) from None
    if tcp is not None:
        log('tinkerglass: TG_PIPE_TCP is set: the PC Display bridge at %s:%d on this PC, not the goggles' % tcp)
        pipe = tg_usb.TcpPipe(*tcp)
        pipe.open()
    else:
        try:
            # A3 (07.12 intake): the video interface first, so a busy one (another PC app) launches nothing
            pipe = tg_usb.open_interface(tg_usb.PROTO_VIDEO, device=_STATE['device'])
            try:
                r = control().launch(BRIDGE_ENTRY, ['-1'], replace=True)
            except Exception:
                pipe.close()
                raise
            log('tinkerglass: PC Display bridge started on the goggles (pid %s%s)'
                % (r.get('pid') or '?', '' if r.get('ready') else ', not reported ready'))
        except (tg_usb.TwoTinkerglass, tg_usb.NewerTinkerglass) as e:   # a retry cannot change either: one device
            raise TinkerglassError(str(e), permanent=True) from None
    link = None
    try:
        info, pending = _handshake(pipe, codec, log)
        log('tinkerglass: bridge protocol v%d, panel %dx%d, %s decoder, capabilities 0x%x'
            % (info['version'], info['fb_w'], info['fb_h'],
               {0: 'no', 1: 'software', 2: 'hardware'}.get(info['decoder'], '?'), info['flags']))
        link = TgLink(pipe, info, pending)
        _STATE['info'] = info
        return link
    finally:
        if link is None:                 # review 39 m5: whatever failed, the video interface is not left open
            pipe.close()
