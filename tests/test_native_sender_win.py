"""windows-native/sgl-capture-win as a sender pipeline (eyepiece-pc/native_sender.py and its wiring).

No GPU, no helper build: the helper's command line, probe and stdin protocol are checked against a fake
helper (tests/fake_native_helper.py) and a fake goggles receiver that speaks the patched bridge's
optional messages (EP_INFO features, EP_CREDIT, EP_NEEDKEY, EP_POSE, EP_VIEW, EP_LATCH).
"""
import io
import socket
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import ep_protocol as ep
import eyepiece_pc as ep_pc
import latency
import native_sender as native
from capture_base import ProbeContext
from capture_win import WindowsBackend
from flvdemux import NativeDemuxer

FAKE = str(Path(__file__).resolve().parent / 'fake_native_helper.py')
HDR = struct.Struct('<4sIBQ')
KEY_AU = b'\x00\x00\x00\x01\x09\xf0\x00\x00\x00\x01\x67\x64\x00\x00\x00\x01\x68\xee\x00\x00\x00\x01\x65\x88'
P_AU = b'\x00\x00\x00\x01\x09\xf0\x00\x00\x00\x01\x41\x9a'
N_AU = b'\x00\x00\x00\x01\x09\xf0\x00\x00\x00\x01\x01\x9a'


def rec(au, flags, t_us, magic=b'SGLF'):
    return HDR.pack(magic, len(au), flags, t_us) + au


def view(t_us, values=(12.5, -3.0, 44.0, -44.0)):
    return HDR.pack(b'SGLV', 16, 0, t_us) + struct.pack('<4f', *values)


# ------------------------------------------------------------------ command line, helper, probe
def test_helper_path_order(tmp_path):
    exe = tmp_path / native.HELPER_NAME
    exe.write_bytes(b'MZ')
    assert native.helper_path(env={native.HELPER_ENV: str(exe)}) == str(exe)
    assert native.helper_path(env={native.HELPER_ENV: str(tmp_path / 'missing.exe')}) is None
    assert native.helper_path(env={native.HELPER_ENV: 'off'}) is None
    repo = tmp_path / 'repo'
    (repo / 'eyepiece-pc').mkdir(parents=True)
    (repo / 'windows-native').mkdir()
    assert native.helper_path(env={}, frozen=False, here=str(repo / 'eyepiece-pc')) is None
    (repo / 'windows-native' / native.HELPER_NAME).write_bytes(b'MZ')
    found = native.helper_path(env={}, frozen=False, here=str(repo / 'eyepiece-pc'))
    assert Path(found) == repo / 'windows-native' / native.HELPER_NAME


def test_display_target_reads_the_adapter_from_the_ddagrab_device():
    assert native.display_target(0) == (0, 0)
    assert native.display_target(2) == (0, 2)
    d = ep_pc.DdaOutput(1, ['-init_hw_device', 'd3d11va=dda:3', '-filter_hw_device', 'dda'])
    assert native.display_target(d) == (3, 1)


def test_native_command():
    cmd = native.native_command('h.exe', ep_pc.DdaOutput(0, ['-init_hw_device', 'd3d11va=dda:1']), 100, 40, 1,
                                control=True, ref_every=2)
    s = ' '.join(cmd)
    assert cmd[0] == 'h.exe'
    for part in ('--adapter 1', '--output 0', '--fps 100', '--bitrate 40000000', '--keyint 100',
                 '--width 1920', '--height 1080', '--ref-every 2', '--control', '--encoder auto'):
        assert part in s, (part, s)
    assert '--pan' not in s and '--frames' not in s
    pan = native.native_command('h.exe', 0, 50, 20.5, 2, pan_ppd=38, margin=(2304, 1296), pan_invert_yaw=True)
    s = ' '.join(pan)
    assert '--bitrate 20500000' in s and '--keyint 100' in s
    assert '--pan 38 --margin 2304x1296 --pan-invert-yaw' in s
    # encoder_command hands capture 'native' to it (one place for the session, probes and the backend), with key
    # pictures on request and one by time (#195), whatever keyframe_s is
    via = ep_pc.encoder_command('ffmpeg', 'desktop', 100, 40, 0, 1, capture=native.NATIVE,
                                native_opts=dict(control=True, ref_every=2))
    assert via[1:] == native.native_command(via[0], 0, 100, 40, 0, control=True, ref_every=2,
                                            key_ms=native.NATIVE_KEY_SAFETY_MS)[1:]


def test_probe_native():
    calls = []

    def run_ok(cmd, **kw):
        calls.append(cmd)
        return SimpleNamespace(returncode=0, stderr=b'sgl-capture-win: capture ...\nRESULT out 90 fps\n')

    def run_bad(cmd, **kw):
        return SimpleNamespace(returncode=1, stderr=b'sgl-capture-win: nvenc: x\nsgl-capture-win: no hardware H.264 encoder\n')
    assert native.probe_native('h.exe', 0, run=run_ok) == (True, '')
    assert '--probe' in calls[0]
    ok, err = native.probe_native('h.exe', 0, run=run_bad)
    assert not ok and 'no hardware H.264 encoder' in err
    ok, err = native.probe_native(None, 0, run=run_ok)
    assert not ok and native.HELPER_NAME in err


def test_backend_offers_native_only_when_asked(monkeypatch):
    monkeypatch.setattr(native, 'helper_path', lambda: 'h.exe')
    monkeypatch.setattr(native, 'probe_native', lambda helper, display: (True, ''))
    logs = []
    ctx = ProbeContext('desktop', 0, lambda *a: (False, 'x'), ['ddagrab'], ['h264_nvenc'], want_capture='native',
                       log=logs.append)
    got = list(WindowsBackend().candidates(ctx))
    assert [(p.capture, p.encoder, p.framing) for p in got] == [('native', 'native', 'sglf')]
    monkeypatch.setattr(native, 'probe_native', lambda helper, display: (False, 'no NVENC'))
    failed = {}
    ctx = ProbeContext('desktop', 0, lambda *a: (False, 'x'), ['ddagrab'], ['h264_nvenc'], want_capture='native',
                       log=logs.append, failed=failed)
    assert list(WindowsBackend().candidates(ctx)) == [] and failed == {'native': 'no NVENC'}
    assert any('no (no NVENC)' in ln for ln in logs)


# ------------------------------------------------------------------ stdin control, credits
def test_native_control_lines_and_closed_pipe():
    buf = io.BytesIO()
    c = native.NativeControl(buf)
    assert c.idr() and c.budget(5) and c.budget(5) and c.budget(None) and c.pose(1.5, -2.25) and c.fps(50)
    assert c.bitrate(12.5) and c.recenter()
    assert buf.getvalue().decode().splitlines() == ['idr', 'budget 5', 'budget off', 'pose 1.5000 -2.2500',
                                                    'fps 50', 'bitrate 12500000', 'recenter']

    class Broken:
        def write(self, b):
            raise BrokenPipeError()

        def flush(self):
            pass

        def close(self):
            pass
    c = native.NativeControl(Broken())
    assert not c.idr() and not c.alive and not c.budget(3)


def test_credit_flow_budget():
    buf = io.BytesIO()
    f = native.CreditFlow()
    assert f.budget() is None                      # no EP_CREDIT yet: the helper is not limited
    f.on_credit({'consumed': 0, 'window': 3, 'skipped': 0})
    f.new_helper(native.NativeControl(buf))
    assert f.budget() == 3                         # nothing in flight: three pictures may come
    for _ in range(3):
        f.on_read()
    assert f.budget() == 3                         # read, queued in the sender: no more yet
    f.on_sent()
    f.on_sent()
    assert f.budget() == 3                         # two in flight, one queued: the window is full
    f.on_credit({'consumed': 2, 'window': 3, 'skipped': 1})
    assert f.budget() == 5                         # two consumed: two more
    f.on_dropped()                                 # the queued one was stale: its slot is free
    assert f.budget() == 6
    f.on_sent(from_helper=False)                   # a pause picture takes a slot too
    assert f.budget() == 5
    f.on_credit({'consumed': 2, 'window': 0, 'skipped': 1})
    assert f.budget() is None                      # pacing off
    lines = buf.getvalue().decode().splitlines()
    assert lines[0] == 'budget 3' and 'budget 5' in lines and 'budget 6' in lines and lines[-1] == 'budget off'
    f.on_credit({'consumed': 3, 'window': 3, 'skipped': 1})
    f.new_helper(native.NativeControl(io.BytesIO()))   # a new helper counts from 0, the connection goes on
    assert f.budget() == 3                         # done 0 + window 3 - (sent 3 - consumed 3)


# ------------------------------------------------------------------ demux, queue, reader, latency join
def test_native_demuxer_records_views_and_flags():
    data = view(1_000_000) + rec(KEY_AU, 1, 1_000_000) + rec(N_AU, 2, 1_010_000) + rec(P_AU, 0, 1_020_000)
    d = NativeDemuxer()
    out = []
    for i in range(0, len(data), 7):                # any split of the byte stream
        out += d.feed_timed(data[i:i + 7])
    assert [(au, key, ts) for au, key, ts, _ in out] == [(KEY_AU, True, 1000), (N_AU, False, 1010), (P_AU, False, 1020)]
    assert out[0][3]['view'] == (12.5, -3.0, 44.0, -44.0) and out[1][3]['view'] is None
    assert [i['nonref'] for *_, i in out] == [False, True, False]
    assert NativeDemuxer().feed(data) == [(KEY_AU, True), (N_AU, False), (P_AU, False)]
    for bad in (HDR.pack(b'SGLV', 12, 0, 0) + bytes(12), HDR.pack(b'SGLX', 1, 0, 0) + b'\0'):
        try:
            NativeDemuxer().feed_timed(bad)
        except ValueError:
            continue
        raise AssertionError('accepted %r' % bad)


def test_fresh_queue_drops_a_late_disposable_picture_without_waiting_for_an_idr():
    t = [0.0]
    q = ep_pc.FreshQueue(100, 1, clock=lambda: t[0])
    drops, idrs = [], []
    q.on_drop, q.on_need_idr = (lambda: drops.append(1)), (lambda: idrs.append(1))
    q.put(('k', 0), True, 0.0)
    assert q.get(0) == (('k', 0), True)
    q.put(('n', 1), False, 0.0, disposable=True)
    t[0] = 1.0                                          # long late
    q.put(('p', 2), False, 1.0)
    assert q.get(0) == (('p', 2), False)                # the chain is whole: the reference goes on
    assert len(drops) == 1 and not idrs and not q.need_idr
    q.put(('p', 3), False, 1.0)
    t[0] = 2.0
    q.put(('p', 4), False, 2.0)
    assert q.get(0) is None                             # a late reference breaks the chain
    assert q.need_idr and len(idrs) == 1 and len(drops) == 3
    q.put(('p', 5), False, 2.0)
    assert q.get(0) is None and len(idrs) == 1          # asked once per break
    q.put(('k', 6), True, 2.0)
    assert q.get(0) == (('k', 6), True) and not q.need_idr


def test_fresh_queue_entries_stay_item_key_time_for_every_picture():
    """What reads FreshQueue.items unpacks (item, key, t), as on main; a non-reference picture keeps that shape."""
    q = ep_pc.FreshQueue(100, 1, clock=lambda: 0.0)
    q.put(('k', 0), True, 0.0)
    q.put(('n', 1), False, 0.0, disposable=True)
    assert [(item, key, t) for item, key, t in q.items] == [(('k', 0), True, 0.0), (('n', 1), False, 0.0)]
    assert q.items == [(('k', 0), True, 0.0), (('n', 1), False, 0.0)]


def test_a_picture_held_by_a_pause_still_gives_its_credit_slot_back():
    """main counts the pictures a pause drops as held, not as late-dropped (1.6.1). Either way the picture is not
    sent, so the helper's credit count must hear of it."""
    t = [0.0]
    q = ep_pc.FreshQueue(100, 1, clock=lambda: t[0])
    drops = []
    q.on_drop = lambda: drops.append(1)
    q.wait_for_key(0.0, held=True)                       # what the send loop does with every tick of a pause
    q.put(('p', 1), False, 0.0)
    assert q.get(0) is None
    assert (q.held, q.dropped, len(drops)) == (1, 0, 1)
    t[0] = 5.0
    q.put(('late', 2), False, 0.0)                       # after a late drop outside a pause: dropped, as before
    q.need_idr, q.wait_held = False, False
    assert q.get(0) is None
    assert (q.held, q.dropped, len(drops)) == (1, 1, 2)


def test_encoder_reader_takes_native_records():
    now_us = int(time.perf_counter() * 1e6)
    data = (view(now_us) + rec(KEY_AU, 1, now_us) + rec(N_AU, 2, now_us + 10_000) + rec(P_AU, 0, now_us + 20_000))
    puts = []

    class Q:
        pileup = False

        def put(self, item, key, t=None, **kw):
            puts.append((item, key, kw))

        def close(self):
            pass
    flow = native.CreditFlow()
    stats = dict(filler_bytes=0, native_flow=flow)
    clock = ep_pc.CaptureClock()
    ep_pc.encoder_reader(io.BytesIO(data), Q(), ep_pc.PileUpGuard(), stats, ep_pc.PtsClock(), capture_clock=clock)
    assert [(item[0], key, kw) for item, key, kw in puts] == [
        (KEY_AU, True, {}), (N_AU, False, {'disposable': True}), (P_AU, False, {})]
    assert clock.mode == 'qpc' and clock.trusted         # QPC microseconds = perf_counter
    pts0 = puts[0][0][1]
    assert stats['views'] == {pts0: (12.5, -3.0, 44.0, -44.0)}
    assert flow.written == 3


def test_frame_join_latch():
    j = latency.FrameJoin()
    for i in range(25):                                  # goggles clock = PC clock + 1 s, 1 ms RTT
        j.pong(i * 1000, i * 1000 + 1_000_500, i * 1000 + 1000)
    j.sent(7, 10_000, t_capture_us=5_000)
    assert j.frame(dict(pts=7, t_recv=1_012_000, t_shown=1_015_000))
    assert not j.latch(dict(pts=7, t_latch=1_020_000, flags=ep.EP_LATCH_REPUSH))   # a re-push does not count
    assert j.latch(dict(pts=7, t_latch=1_020_000, flags=0))
    assert not j.latch(dict(pts=7, t_latch=1_030_000, flags=0))                     # first latch only
    st = j.stats()
    assert abs(st['lat_latch_p95_ms'] - 15.0) <= 0.6, st
    assert j.line(st).startswith('capture->latch p50 15 p95 15 ms')


# ------------------------------------------------------------------ one session against fake goggles
class Goggles:
    """Fake patched bridge: EP_INFO with features, consumes one AU every `consume_s`, EP_CREDIT after each,
    EP_NEEDKEY once at `needkey_at` s, EP_POSE every 10 ms; records everything the PC sends."""

    def __init__(self, life_s, window=3, consume_s=0.03, needkey_at=None, features=0x000F):
        self.srv = socket.socket()
        self.srv.bind(('127.0.0.1', 0))
        self.srv.listen(1)
        self.port = self.srv.getsockname()[1]
        self.life_s, self.window, self.consume_s = life_s, window, consume_s
        self.needkey_at, self.features = needkey_at, features
        self.msgs = []                   # (t, type, flags, payload)
        self.max_in_flight = []          # (t, received - consumed) at each video
        self.needkey_t = None
        self.lock = threading.Lock()
        self.received = self.consumed = 0
        self.pacing = 0
        threading.Thread(target=self._run, daemon=True).start()

    def _send(self, conn, msg):
        with self.lock:
            conn.sendall(msg)

    def _credit(self, conn):
        body = struct.pack('<IIII', self.consumed, self.pacing, 0, 0)
        self._send(conn, ep.header(ep.EP_CREDIT, len(body)) + body)

    def _run(self):
        conn, _ = self.srv.accept()
        conn.settimeout(0.005)
        info = struct.pack('<IHHBBH', 1, 1920, 1080, 2, 1, self.features)
        self._send(conn, ep.header(ep.EP_INFO, len(info)) + info)
        rd = ep.Reader()
        t0 = time.perf_counter()
        last_consume = last_pose = t0
        yaw = 0.0
        while time.perf_counter() - t0 < self.life_s:
            try:
                b = conn.recv(1 << 16)
                if not b:
                    break
            except socket.timeout:
                b = b''
            except OSError:
                break
            now = time.perf_counter()
            for mtype, flags, payload in rd.feed(b):
                self.msgs.append((now, mtype, flags, payload))
                if mtype == ep.EP_CTRL and payload[0] == ep.EP_OP_PACING:
                    self.pacing = payload[1]
                    self._credit(conn)
                elif mtype == ep.EP_VIDEO:
                    self.received += 1
                    self.max_in_flight.append((now, self.received - self.consumed))
            if self.pacing and now - last_consume >= self.consume_s and self.consumed < self.received:
                self.consumed += 1
                last_consume = now
                self._credit(conn)
            if now - last_pose >= 0.01:
                yaw += 0.1
                pose = struct.pack('<QfffBBH', int(now * 1e6), yaw, 1.0, 0.0, 1, 0, 0)
                self._send(conn, ep.header(ep.EP_POSE, len(pose)) + pose)
                last_pose = now
            if self.needkey_at is not None and self.needkey_t is None and now - t0 >= self.needkey_at:
                self.needkey_t = now
                self._send(conn, ep.header(ep.EP_NEEDKEY, 0))
        try:
            conn.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        conn.close()
        self.srv.close()

    def of(self, mtype):
        return [m for m in self.msgs if m[1] == mtype]


def run_session(monkeypatch, tmp_path, life_s=3.0, **kw):
    log = tmp_path / 'helper.log'
    seen = {}

    def command(*a, **k):
        seen.update(k)
        opts = k.get('native_opts') or {}
        cmd = [sys.executable, FAKE, str(log), '--fps', str(kw.get('helper_fps', 100)),
               '--ref-every', str(opts.get('ref_every', 1))]
        if opts.get('control'):
            cmd.append('--control')
        if opts.get('stats_ms'):
            cmd += ['--stats-ms', str(opts['stats_ms'])]
        cmd += list(kw.get('helper_args', ()))
        if opts.get('pan_ppd'):
            cmd += ['--pan', str(opts['pan_ppd'])]
        if kw.get('helper_keyint'):
            cmd += ['--keyint', str(kw['helper_keyint'])]
        return cmd
    monkeypatch.setattr(ep_pc, 'encoder_command', command)
    g = Goggles(life_s, **{k: v for k, v in kw.items() if k in ('window', 'consume_s', 'needkey_at', 'features')})
    lines = []
    args = SimpleNamespace(source='desktop', mbit=40, display=0, keyframe_seconds=1, frames=0,
                           host='127.0.0.1', port=g.port, headtrack=False, opentrack_port=0,
                           blind_seconds=1e9, on_stats=lines.append, on_goggles_log=lambda s: None,
                           on_picture=lambda *a: None, pacing=kw.get('pacing', 0), latch=kw.get('latch', False),
                           pan=kw.get('pan', False), pan_ppd=38.0, pan_invert_yaw=False, pan_invert_pitch=False,
                           window_margin=kw.get('margin'), ref_every=0)
    if kw.get('idle') is not None:
        args.idle_watch = kw['idle']
    if kw.get('plan') is not None:
        args.plan = kw['plan']
    r = ep_pc.session(args, 'ffmpeg', native.NATIVE, native.NATIVE_ENCODER, 100)
    time.sleep(0.2)
    helper_lines = log.read_text().splitlines() if log.exists() else []
    return r, g, helper_lines, seen, lines


def test_session_paces_the_helper_by_the_goggles_credit(monkeypatch, tmp_path):
    # judge the pacing, not the drop rule: on a busy machine a picture now and then reaches the sender more than
    # 2 periods (20 ms) after the helper stamped it and is dropped, as it should be. That failed this test (#322)
    monkeypatch.setattr(ep_pc, 'FRESH_PERIODS', 1000)
    r, g, helper, seen, lines = run_session(monkeypatch, tmp_path, life_s=3.8, pacing=3, latch=True, consume_s=0.03)
    ctrl = [(p[0], p[1] if len(p) > 1 else None) for _, _, _, p in g.of(ep.EP_CTRL)]
    assert (ep.EP_OP_PACING, 3) in ctrl and (ep.EP_OP_LATCH, 1) in ctrl, ctrl
    assert seen['native_opts']['ref_every'] == 2 and seen['native_opts']['control']    # pacing: R N R N
    budgets = [ln for ln in helper if ' budget ' in ln]
    assert budgets and budgets[0].split()[1:] == ['budget', '3'], helper[:5]
    # the opt-ins went before the first picture, so the window holds from the first picture on
    assert max(n for _, n in g.max_in_flight) <= 3, g.max_in_flight[:10]
    t = [m[0] for m in g.of(ep.EP_VIDEO)]
    rate = (len(t) - 1) / (t[-1] - t[0])
    assert 25 <= rate <= 40, rate                      # the goggles' pace (33/s), not the helper's 100/s
    assert lines and all('late-dropped 0 ' in ln for ln in lines if 'late-dropped' in ln), lines
    # in pictures, where the clock has no say: none waits or gets lost in the sender, so the helper wrote no more
    # than the goggles received plus the window (its log gives its picture count before each command it got)
    assert int(helper[-1].split()[0]) <= len(t) + 3, (helper[-1], len(t))


def test_session_asks_the_helper_for_an_idr_on_needkey(monkeypatch, tmp_path):
    r, g, helper, seen, lines = run_session(monkeypatch, tmp_path, life_s=2.5, needkey_at=1.0)
    assert g.needkey_t is not None
    assert any(ln.split()[1:] == ['idr'] for ln in helper), helper
    keys_after = [t for t, mtype, flags, _ in g.msgs
                  if mtype == ep.EP_VIDEO and flags & ep.EP_FLAG_KEY and t > g.needkey_t]
    assert keys_after and keys_after[0] - g.needkey_t < 0.1, keys_after[:2]
    assert not any(m[1] == ep.EP_CTRL and m[3][0] == ep.EP_OP_PACING for m in g.msgs)   # not asked for


class Pauser:
    """Stand-in for IdleWatch: paused from `start` to `end` seconds after it was made."""

    def __init__(self, start, end):
        self.t0, self.start, self.end = time.perf_counter(), start, end
        self.resumed_t = None

    def poll(self):
        pass

    @property
    def paused(self):
        dt = time.perf_counter() - self.t0
        if dt >= self.end and self.resumed_t is None:
            self.resumed_t = time.perf_counter()
        return self.start <= dt < self.end


def test_session_asks_the_helper_for_an_idr_when_a_pause_ends(monkeypatch, tmp_path):
    pauser = Pauser(0.8, 1.3)
    r, g, helper, seen, lines = run_session(monkeypatch, tmp_path, life_s=2.3, idle=pauser)
    assert pauser.resumed_t is not None
    assert [ln.split()[1:] for ln in helper].count(['idr']) >= 1, helper
    keys = [t for t, mtype, flags, _ in g.msgs if mtype == ep.EP_VIDEO and flags & ep.EP_FLAG_KEY]
    after = [t for t in keys if t >= pauser.resumed_t]
    # the fake helper makes no periodic keyframes: only the first one and the one asked for
    assert after and after[0] - pauser.resumed_t < 0.1, (keys, pauser.resumed_t)
    videos = [t for t, mtype, _, _ in g.msgs if mtype == ep.EP_VIDEO]
    assert not [t for t in videos if pauser.t0 + 0.85 < t < pauser.resumed_t]     # nothing while paused


def test_session_with_credit_pacing_resumes_right_after_a_pause(monkeypatch, tmp_path):
    # the queue drops P pictures during a pause itself (counted); the helper's periodic IDRs come out
    # of it and are not sent either: they must count as done too, or each one takes a picture off the
    # budget for good and after `window` of them nothing comes until the stall restart (STALL_S)
    pauser = Pauser(0.8, 1.3)
    r, g, helper, seen, lines = run_session(monkeypatch, tmp_path, life_s=2.3, pacing=3, idle=pauser,
                                            consume_s=0.03, helper_keyint=10)
    assert pauser.resumed_t is not None
    videos = [t for t, mtype, _, _ in g.msgs if mtype == ep.EP_VIDEO]
    after = [t for t in videos if t >= pauser.resumed_t]
    assert after and after[0] - pauser.resumed_t < 0.2, (len(videos), pauser.resumed_t)
    assert len(after) >= 10, len(after)                # the goggles' pace again (33/s), not one picture
    assert max(n for _, n in g.max_in_flight) <= 3, g.max_in_flight[-10:]


def test_session_pan_with_window_steering(monkeypatch, tmp_path):
    r, g, helper, seen, lines = run_session(monkeypatch, tmp_path, life_s=2.0, pan=True, margin=(2304, 1296))
    w, h = struct.unpack_from('<HH', g.of(ep.EP_STREAM)[0][3])
    assert (w, h) == (2304, 1296)
    assert seen['native_opts']['margin'] == (2304, 1296) and seen['native_opts']['pan_ppd'] == 38.0
    assert any(ln.split()[1] == 'pose' for ln in helper)
    order = [m for m in g.msgs if m[1] in (ep.EP_VIEW, ep.EP_VIDEO)]
    views = [i for i, m in enumerate(order) if m[1] == ep.EP_VIEW]
    assert len(views) > 20
    for i in views:                                    # each EP_VIEW right before the picture of its pts
        assert order[i + 1][1] == ep.EP_VIDEO
        assert struct.unpack_from('<Q', order[i][3])[0] == struct.unpack_from('<Q', order[i + 1][3])[0]


def test_session_pan_without_window_steering_on_an_old_bridge(monkeypatch, tmp_path):
    r, g, helper, seen, lines = run_session(monkeypatch, tmp_path, life_s=1.5, pan=True, margin=(2304, 1296),
                                            features=0)
    assert struct.unpack_from('<HH', g.of(ep.EP_STREAM)[0][3]) == (1920, 1080)
    assert seen['native_opts']['margin'] is None and not g.of(ep.EP_VIEW)
    assert any('no window steering' in ln for ln in lines)


def test_helper_exits_when_its_stdin_closes(tmp_path):
    p = subprocess.Popen([sys.executable, FAKE, str(tmp_path / 'l'), '--control'], stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    time.sleep(0.3)
    native.NativeControl(p.stdin).close()
    p.stdout.close()
    assert p.wait(5) is not None


def test_no_picture_of_the_windows_helper_leaves_before_its_first_keyframe():
    """The rule main has for the macOS helper (#64): a helper is a separate process, so its first record is not
    trusted to be a keyframe. The Windows helper's stream is known by its first bytes; a picture dropped there
    gives its credit slot back."""
    now_us = int(time.perf_counter() * 1e6)
    data = (rec(P_AU, 0, now_us) + rec(N_AU, 2, now_us + 10_000) + rec(KEY_AU, 1, now_us + 20_000)
            + rec(P_AU, 0, now_us + 30_000))
    flow = native.CreditFlow()
    stats = dict(filler_bytes=0, native_flow=flow)
    fq = ep_pc.FreshQueue(100, 1)
    ep_pc.encoder_reader(io.BytesIO(data), fq, ep_pc.PileUpGuard(), stats, ep_pc.PtsClock(),
                         capture_clock=ep_pc.CaptureClock())
    assert [(item[0], key) for item, key, _t in fq.items] == [(KEY_AU, True), (P_AU, False)]
    assert stats['before_first_key_dropped'] == 2
    assert (flow.written, flow.done) == (4, 2)


class _GateLock:
    """A lock that holds back one thread's second entry until `hold` is set: it opens the window between
    two critical sections of that thread to another thread, so the test needs no timing luck."""

    def __init__(self):
        self.inner = threading.Lock()
        self.hold = threading.Event()
        self.first = None
        self.exits = {}

    def __enter__(self):
        me = threading.current_thread()
        if me is self.first and self.exits.get(me):
            self.hold.wait(5)
        self.inner.acquire()

    def __exit__(self, *exc):
        me = threading.current_thread()
        self.exits[me] = self.exits.get(me, 0) + 1
        self.inner.release()


def test_budget_check_and_write_are_one_step():
    """Two threads set the budget (the reader thread on EP_CREDIT, the send loop on a drop). The helper must end
    up with the number last_budget holds; else a later budget() of that number is skipped and never sent."""
    buf = io.BytesIO()
    c = native.NativeControl(buf)
    gate = c.lock = _GateLock()
    t = threading.Thread(target=c.budget, args=(5,))
    gate.first = t
    t.start()
    deadline = time.monotonic() + 5
    while not gate.exits.get(t) and time.monotonic() < deadline:
        time.sleep(0.005)
    c.budget(6)                         # the other thread, between the first thread's check and its write
    gate.hold.set()
    t.join(5)
    lines = buf.getvalue().decode().splitlines()
    assert lines[-1] == 'budget %d' % c.last_budget == 'budget 6', lines


def _refused(argv, capsys):
    try:
        ep_pc.parse_args(argv)
    except SystemExit as e:
        assert e.code == 2
        return capsys.readouterr().err
    raise AssertionError('accepted %r' % (argv,))


def test_capture_native_is_offered_on_windows_only(monkeypatch, capsys):
    """Like sck on macOS: off Windows the option is not among the choices, from the command line or from
    SHRAMKO_CAPTURE (before, it got through and the session failed later with a TypeError: no helper path)."""
    monkeypatch.delenv('SHRAMKO_CAPTURE', raising=False)
    for win, mac, linux in ((False, False, True), (False, True, False)):
        monkeypatch.setattr(ep_pc, 'IS_WINDOWS', win)
        monkeypatch.setattr(ep_pc, 'IS_MAC', mac)
        monkeypatch.setattr(ep_pc, 'IS_LINUX', linux)
        assert 'invalid choice' in _refused(['--capture', 'native'], capsys)
        monkeypatch.setenv('SHRAMKO_CAPTURE', 'native')
        assert 'unsupported SHRAMKO_CAPTURE value' in _refused([], capsys)
        monkeypatch.delenv('SHRAMKO_CAPTURE')
    monkeypatch.setattr(ep_pc, 'IS_WINDOWS', True)
    monkeypatch.setattr(ep_pc, 'IS_MAC', False)
    monkeypatch.setattr(ep_pc, 'IS_LINUX', False)
    assert ep_pc.parse_args(['--capture', 'native']).capture == 'native'


def test_pan_on_windows_only_with_the_native_helper(monkeypatch, capsys):
    """--pan's help says: Linux, and Windows with --capture native. The Linux-only check refused it there too."""
    monkeypatch.delenv('SHRAMKO_CAPTURE', raising=False)
    monkeypatch.setattr(ep_pc, 'IS_WINDOWS', True)
    monkeypatch.setattr(ep_pc, 'IS_MAC', False)
    monkeypatch.setattr(ep_pc, 'IS_LINUX', False)
    a = ep_pc.parse_args(['--capture', 'native', '--pan'])
    assert a.capture == 'native' and a.pan
    assert '--pan is only available on Linux' in _refused(['--pan'], capsys)      # ddagrab has no pan


def test_native_options_range_checked_and_refused_without_native(monkeypatch, capsys):
    """PR #160 intake m1, m2: a negative --pacing raised in the session, --ref-every out of 1..16 made the
    helper exit 2 on every start, and all three options were silently ignored without --capture native."""
    monkeypatch.delenv('SHRAMKO_CAPTURE', raising=False)
    monkeypatch.setattr(ep_pc, 'IS_WINDOWS', True)
    monkeypatch.setattr(ep_pc, 'IS_MAC', False)
    monkeypatch.setattr(ep_pc, 'IS_LINUX', False)
    nat = ['--capture', 'native']
    for argv, message in ((['--pacing', '-1'], '--pacing must be 0 to 30'),
                          (['--pacing', '31'], '--pacing must be 0 to 30'),
                          (['--ref-every', '-1'], '--ref-every must be 0 to 16'),
                          (['--ref-every', '17'], '--ref-every must be 0 to 16')):
        assert message in _refused(nat + argv, capsys)
    for argv, flag in ((['--pacing', '3'], '--pacing'), (['--ref-every', '2'], '--ref-every'),
                       (['--window-margin', '2304x1296', '--pan'], '--window-margin')):
        assert '%s needs --capture native' % flag in _refused(argv, capsys)
    assert '--window-margin needs --pan' in _refused(nat + ['--window-margin', '2304x1296'], capsys)
    a = ep_pc.parse_args(nat + ['--pacing', '30', '--ref-every', '16', '--pan', '--window-margin', '2304x1296'])
    assert (a.pacing, a.ref_every, a.window_margin) == (30, 16, (2304, 1296))
    a = ep_pc.parse_args([])
    assert (a.pacing, a.ref_every, a.window_margin) == (0, 0, None)
