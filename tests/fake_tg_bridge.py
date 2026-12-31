"""Fake tinkerglass goggles for tests: a PC Display bridge (protocol v4) on loopback TCP and a control
link pipe in memory. No device. Part of Shramko Goggles Link (AGPL-3.0-or-later).

FakeTgBridge answers like pcdisplay_bridge: Info after the first record, ConfigureAck(id) for a
Configure, Pong for a Ping (goggles clock = PC clock + offset), Frame for each Video once
configured (a Video before that drops the client, as the bridge does), Poses while head tracking is
on, and closes at Quit. Options make it misbehave the ways the sender must handle.
"""
import socket
import struct
import threading
import time

import tg_wire as tg

OFFSET_US = 987_654_321


def qpc_us():
    return time.perf_counter_ns() // 1000


def _env(tag, body, req_id=None):
    m = tg.Msg()
    if req_id is not None:
        m.string(tg.T_ID, req_id)
    return tg.record(m.raw(tag, body.finish()).finish())


class FakeTgBridge(threading.Thread):
    def __init__(self, version=4, configure_status=0, shown_delay_us=8000, back_after_frames=0,
                 info_delay_s=0.0, silent=False):
        super().__init__(daemon=True)
        self.version, self.configure_status = version, configure_status
        self.shown_delay_us, self.back_after_frames = shown_delay_us, back_after_frames
        self.info_delay_s, self.silent = info_delay_s, silent
        self.srv = socket.socket()
        self.srv.bind(('127.0.0.1', 0))
        self.srv.listen(4)
        self.srv.settimeout(0.2)
        self.port = self.srv.getsockname()[1]
        self.stop = threading.Event()
        self.lock = threading.Lock()
        self.seen = []              # (kind, detail) of every record received, in order
        self.video = 0
        self.headtrack = False
        self.configured = False
        self.dropped_for = None     # why the fake dropped the client, if it did
        self.connections = 0

    def now(self):
        return qpc_us() + OFFSET_US

    def _note(self, kind, detail=None):
        with self.lock:
            self.seen.append((kind, detail))

    def kinds(self):
        with self.lock:
            return [k for k, _ in self.seen]

    def run(self):
        with self.srv:
            while not self.stop.is_set():
                try:
                    c, _ = self.srv.accept()
                except socket.timeout:
                    continue
                except OSError:
                    return
                self.connections += 1
                with c:
                    self._serve(c)

    def _send(self, c, data):
        try:
            c.sendall(data)
        except OSError:
            pass

    def _serve(self, c):
        c.settimeout(0.05)
        rr = tg.RecordReader()
        info_sent = False
        self.configured = False
        last_pose = 0.0
        while not self.stop.is_set():
            if self.headtrack and time.monotonic() - last_pose >= 0.01:
                last_pose = time.monotonic()
                body = tg.Msg()
                body.parts.append(b'\x0d' + struct.pack('<f', 12.5))     # yaw (fixed32, field 1)
                body.parts.append(b'\x15' + struct.pack('<f', -3.0))     # pitch
                body.parts.append(b'\x1d' + struct.pack('<f', 1.25))     # roll
                body.uint(4, self.now()).boolean(5, True).uint(6, 3)
                self._send(c, _env(tg.T_POSE, body))
            try:
                data = c.recv(1 << 20)
            except socket.timeout:
                continue
            except OSError:
                return
            if not data:
                return
            try:
                envs = rr.feed(data)
            except tg.ProtoError as e:
                self.dropped_for = str(e)
                return
            for env in envs:
                f = tg.fields(env)
                req_id = tg.text(f, tg.T_ID)
                tag = next(t for t in f if t != tg.T_ID)
                body = tg.fields(tg.last(f, tag, b''))
                if not info_sent and not self.silent:
                    time.sleep(self.info_delay_s)
                    info = tg.Msg().uint(1, self.version).uint(2, 1920).uint(3, 1080).uint(4, 2).uint(6, 64)
                    self._send(c, _env(tg.T_INFO, info))
                    info_sent = True
                if tag == tg.T_PING:
                    self._note('ping')
                    pong = tg.Msg().uint(1, tg.last(body, 1)).uint(2, self.now())
                    self._send(c, _env(tg.T_PONG, pong))
                elif tag == tg.T_CONFIGURE:
                    self._note('configure', (tg.last(body, 1), tg.last(body, 2), req_id))
                    self.configured = self.configure_status == 0
                    self._send(c, _env(tg.T_CONFIGURE_ACK, tg.Msg().uint(2, self.configure_status), req_id))
                elif tag == tg.T_VIDEO:
                    if not self.configured:
                        self.dropped_for = 'video before an acknowledged configure'
                        return
                    self.video += 1
                    self._note('video', (tg.last(body, 1), bool(tg.last(body, 3)), len(tg.last(body, 4, b''))))
                    t_recv = self.now()
                    fr = (tg.Msg().uint(1, tg.last(body, 1)).uint(2, t_recv).uint(3, t_recv + self.shown_delay_us)
                          .uint(4, 2500).uint(6, 1))
                    self._send(c, _env(tg.T_FRAME, fr))
                    if self.back_after_frames and self.video >= self.back_after_frames:
                        self._send(c, _env(tg.T_LOG, tg.Msg().string(1, 'Back clicked → exiting')))
                        time.sleep(0.05)
                        return
                elif tag == tg.T_CONTROL:
                    op, on = tg.last(body, 1), bool(tg.last(body, 2))
                    self._note('control', (op, on))
                    if op == tg.OP_HEADTRACK:
                        self.headtrack = on
                    elif op == tg.OP_QUIT:
                        return
                else:
                    self._note('other', tag)

    def close(self):
        self.stop.set()
        self.join(timeout=3)


class FakeControlPipe:
    """core.link on control 1, in memory: Hello -> Welcome, Launch, Status, ReadFile."""

    def __init__(self, launch_code=0, files=None, tgd='{"battery":{"soc":64,"charging":false,"temp_c10":310}}',
                 junk_first=False, apps=(), protocol=1):
        self.protocol = protocol     # 2: tinkerglass' main (225afd69): its own number, then it closes
        self.launch_code, self.files, self.tgd = launch_code, dict(files or {}), tgd
        self.apps = list(apps)       # (entry, pid) of Status.apps; pid 0: not running
        self.out = []
        self.requests = []
        self.closed = False
        if junk_first:     # a reply queued for an earlier client: skipped until the Welcome
            self.out.append(self._server(tg.Msg().message(2, tg.Msg().uint(1, 77).uint(2, 0))))

    @staticmethod
    def _server(msg):
        return tg.control_frame(msg.finish())

    def send(self, data, timeout_ms=0):
        for payload in tg.FrameReader().feed(data):
            m = tg.fields(payload)
            if 1 in m:
                h = tg.fields(tg.last(m, 1, b''))
                self.requests.append(('hello', tg.last(h, 1), tg.text(h, 3)))
                w = tg.Msg().uint(1, self.protocol).string(2, '0.9.0-test')
                if self.protocol > 1:                                         # fields 3 and 4 are gone there
                    self.out.append(self._server(tg.Msg().message(1, w)))
                    return
                w.uint(3, 1).raw(4, tg.varint(1) + tg.varint(2) + tg.varint(4))          # packed capabilities
                self.out.append(self._server(tg.Msg().message(1, w)))
            elif 2 in m:
                r = tg.fields(tg.last(m, 2, b''))
                rid = tg.last(r, 1)
                resp = tg.Msg().uint(1, rid)
                if 2 in r:
                    ln = tg.fields(tg.last(r, 2, b''))
                    self.requests.append(('launch', tg.text(ln, 1), [a.decode() for a in ln.get(2, [])],
                                          bool(tg.last(ln, 3)), tg.last(ln, 4)))
                    resp.uint(2, self.launch_code)
                    if self.launch_code == 0:
                        resp.message(4, tg.Msg().uint(1, 4242).boolean(2, True))
                    else:
                        resp.string(3, 'no app entry pcdisplay')
                elif 3 in r:
                    self.requests.append(('status',))
                    st = tg.Msg().string(1, '0.9.0-test').string(2, 'boot').boolean(3, True)
                    for entry, pid in self.apps:
                        st.message(4, tg.Msg().string(1, entry).string(2, entry).uint(3, pid))
                    resp.message(5, st.string(5, self.tgd))
                elif 6 in r:
                    rf = tg.fields(tg.last(r, 6, b''))
                    path = tg.text(rf, 1)
                    self.requests.append(('read', path))
                    data = self.files.get(path)
                    fd = tg.Msg().boolean(1, data is not None)
                    if data is not None:                 # as core.link: offset < 0 from the end, length <= 12 KiB
                        off = tg.int64(tg.last(rf, 2))
                        n = min(tg.last(rf, 3) or tg.FILE_CHUNK, tg.FILE_CHUNK)
                        start = max(0, len(data) + off) if off < 0 else min(off, len(data))
                        fd.uint(2, len(data)).uint(3, start).bytes_(4, data[start:start + n])
                    resp.message(8, fd)
                self.out.append(self._server(tg.Msg().message(2, resp)))

    def recv(self, timeout_ms=500):
        if self.out:
            return self.out.pop(0)
        time.sleep(min(timeout_ms, 20) / 1000.0)
        return b''

    def close(self):
        self.closed = True
