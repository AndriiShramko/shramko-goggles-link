"""Stock routing and transport: fake USB only, with a real encoded loopback below."""
import queue
import io
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

import bridge_goggles2 as bridge
import device_profiles
import eyepiece_pc
import goggles_connection as gc
import goggles_usb
from stock_bridge.control import V1Stream
from test_bridge_protocol import reply


def real_ffmpeg():
    """ffmpeg for the tests that encode for real; the Windows CI runner has none."""
    try:
        return eyepiece_pc.find_ffmpeg()
    except SystemExit:
        pytest.skip('needs ffmpeg')


class FakeLink:
    iface, kind = 4, 'fake'

    def __init__(self, identity=b'E3T ZV900 AC', reject_sim=False):
        self.identity, self.reject_sim = identity, reject_sim
        self.incoming, self.decoder = queue.Queue(), V1Stream()
        self.requests, self.video = [], []
        self.opened = self.closed = 0

    def open(self):
        self.opened += 1

    def close(self):
        self.closed += 1

    def read(self, length=65536, timeout_ms=100):
        try:
            return self.incoming.get(timeout=min(.02, timeout_ms / 1000))
        except queue.Empty:
            return b''

    def write(self, data, timeout_ms=500):
        for request in self.decoder.feed(data):
            self.requests.append(request)
            if request.command == (11, 83):
                self.video.append(request)
            else:
                payload = b'\0' + self.identity if request.command == (0, 255) else b'\0'
                if request.command == (11, 26) and self.reject_sim:
                    payload = b'\xd6'
                self.incoming.put(reply(request, payload).serialize())


def goggles(link, code=None):
    return SimpleNamespace(links=[link], device_code=code, bus_name='e3t-test', port='1-2')


@pytest.mark.parametrize('code', ['zv900', 'zv901'])
def test_identity_probe_does_not_send_service_or_simulator_commands(code):
    link = FakeLink(('E3T ' + code.upper() + ' AC').encode())
    profile = gc.identify(goggles(link))
    assert profile.code == code
    assert [r.command for r in link.requests] == [(0, 255)]
    assert link.opened == link.closed == 1


def test_named_goggles3_routing_sends_nothing():
    link = FakeLink()
    assert gc.identify(goggles(link, 'zv902')).path == 'receiver'
    assert not link.requests and link.opened == 0


def test_already_enabled_goggles3_without_model_in_usb_name(monkeypatch):
    import deploy_goggles3 as deploy
    g = goggles(FakeLink())
    g.adb_mode, g.candidate_count = True, 1
    monkeypatch.setattr(deploy, 'find_adb', lambda: 'fake-adb')
    monkeypatch.setattr(deploy, 'Adb', lambda _: SimpleNamespace(find_goggles=lambda: 'selected-g3'))
    assert gc.identify(g).code == 'zv902'
    assert not g.links[0].requests
    g.candidate_count = 2
    with pytest.raises(SystemExit, match='several DJI devices'):
        gc.identify(g)


def test_unknown_identity_is_never_allowed_to_stream(monkeypatch):
    link = FakeLink(b'E3T UNKNOWN AC')
    monkeypatch.setattr(goggles_usb.Goggles, 'open', lambda *a, **k: goggles(link))
    with pytest.raises(SystemExit, match='Unknown DJI model'):
        gc.select_once()
    assert all(r.command == (0, 255) for r in link.requests)


def test_frame_limit_and_reference_resynchronization_on_every_os():
    guard = bridge.FrameGuard()
    aud = b'\0\0\0\1\x09\xf0'
    idr = b'\0\0\0\1\x65' + b'a' * 50
    delta = b'\0\0\0\1\x41abc'
    assert guard.accept(aud + delta) is None
    assert guard.accept(aud + idr) == idr
    assert guard.accept(aud + delta) == delta
    assert guard.accept(aud + idr + b'x' * bridge.MAX_FRAME_BYTES) is None
    assert guard.accept(aud + delta) is None
    assert guard.accept(aud + idr) == idr
    assert guard.oversize == 1
    assert guard.oversize_streak == 0


def test_recovered_keyframes_reset_oversize_streak_in_a_long_session():
    guard = bridge.FrameGuard()
    idr = b'\0\0\0\1\x65abc'
    large = idr + b'x' * 56_000
    for _ in range(10):
        assert guard.accept(large) is None
        assert guard.oversize_streak == 1
        assert guard.accept(idr) == idr
        assert guard.oversize_streak == 0
    assert guard.oversize == 10


@pytest.mark.parametrize('requested_fps, expected_fps, expected_rate', [(0, 100, '40000000'),
                                                                    (120, 100, '40000000'),
                                                                    (50, 50, '20000000')])
def test_native_mode_keeps_full_rate_and_has_no_global_quality_floor(monkeypatch, requested_fps, expected_fps, expected_rate):
    monkeypatch.setattr(eyepiece_pc, 'find_ffmpeg', lambda explicit=None: 'ffmpeg')   # not run here
    monkeypatch.setattr(eyepiece_pc, 'IS_MAC', True)
    args = eyepiece_pc.parse_args([])
    args.fps = requested_fps
    monkeypatch.setattr(eyepiece_pc, 'working_pipelines', lambda *a, **k: [('sck', 'h264_videotoolbox')])
    called = []
    monkeypatch.setattr(bridge, 'stream_link', lambda *a, **k: called.append((a, k)))
    connection = gc.Connection(device_profiles.lookup('zv900'), goggles(FakeLink()))
    bridge.run(args, connection, log=lambda _: None)
    positional, options = called[0]
    command, fps = positional[3:5]
    assert fps == expected_fps and command[command.index('--bitrate') + 1] == expected_rate
    assert command[command.index('--max-frame-bytes') + 1] == '56000'
    assert '--min-qp' not in command and options['retry_commands'] == []


def test_mac_test_pattern_uses_the_same_frame_budget_encoder(monkeypatch):
    monkeypatch.setattr(eyepiece_pc, 'IS_MAC', True)
    args = eyepiece_pc.parse_args(['--source', 'test'])
    cmd = bridge.encoder_command(args, 'ffmpeg', 'test', 'h264_videotoolbox', 100, 40)
    assert cmd[0] == eyepiece_pc.find_sck()
    assert '--test-pattern' in cmd and '--max-frame-bytes' in cmd
    # keyframes are the coarsest pictures under the frame budget: one every 3 s, not every second
    assert cmd[cmd.index('--keyint') + 1] == '300'
    assert '--min-qp' not in cmd


def test_stock_encoder_budget_preserves_mac_window_display_and_zoom(monkeypatch):
    monkeypatch.setattr(eyepiece_pc, 'IS_MAC', True)
    args = eyepiece_pc.parse_args(['--window', '42'])
    cmd = bridge.encoder_command(args, 'ffmpeg', 'sck', 'h264_videotoolbox', 100, 20)
    assert cmd[cmd.index('--window') + 1] == '42'
    assert cmd[cmd.index('--max-frame-bytes') + 1] == '56000'
    assert '--min-qp' not in cmd
    args.window, args.zoom = 0, 1.5
    cmd = bridge.encoder_command(args, 'ffmpeg', 'sck', 'h264_videotoolbox', 100, 20)
    assert '--display' in cmd and cmd[cmd.index('--zoom') + 1] == '1.5'
    cmd = bridge.encoder_command(args, 'ffmpeg', 'gdigrab', 'h264_nvenc', 100, 40)
    assert int(cmd[cmd.index('-bufsize') + 1]) <= 56000 * 8


@pytest.mark.parametrize('entry', ['windows', 'mac'])
def test_launchers_dispatch_stock_without_adb_or_deployment(monkeypatch, entry):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'mac'))
    import deploy_goggles3 as deploy
    import goggles_link_mac
    import shramko_goggles_link
    connection = gc.Connection(device_profiles.lookup('zv900'))
    monkeypatch.setattr(gc, 'wait_for_connection', lambda *a, **k: connection)

    def forbidden(*a, **k):
        raise AssertionError('stock path reached ADB / deployment')

    for name in ('find_adb', 'Adb', 'deploy', 'stop_receiver'):
        monkeypatch.setattr(deploy, name, forbidden)
    calls = []
    monkeypatch.setattr(bridge, 'run', lambda args, selected, **kw: calls.append((args, selected)))
    if entry == 'mac':
        monkeypatch.setattr(sys, 'argv', ['goggles_link_mac.py', '--source', 'test', '--window', '42'])
        monkeypatch.setattr(eyepiece_pc, 'IS_MAC', True)
        goggles_link_mac.main()
        assert calls[0][0].window == 42
    else:
        monkeypatch.setattr(sys, 'argv', ['shramko_goggles_link.py', '--once'])
        monkeypatch.setattr(shramko_goggles_link, 'start_log', lambda: None)
        monkeypatch.setattr(shramko_goggles_link, 'environment_report', lambda: '')
        shramko_goggles_link.main()
    assert calls[0][1] is connection


def test_real_h264_through_fake_usb_decodes_all_sent_frames(tmp_path):
    """Real ffmpeg encoder -> stock packetizer -> fake goggles -> real ffmpeg decoder."""
    ffmpeg = real_ffmpeg()
    args = eyepiece_pc.parse_args(['--source', 'test', '--encoder', 'libx264', '--frames', '20'])
    cmd = bridge.encoder_command(args, ffmpeg, 'test', 'libx264', 50, 8)
    link, logs = FakeLink(), []
    count = bridge.stream_link(link, device_profiles.lookup('zv900'), args, cmd, 50, logs.append)
    assert count == 20 and link.opened == link.closed == 1
    assert all(r.command in ((0, 0), (0, 255), (11, 26), (11, 83)) for r in link.requests)
    raw = b''.join(p.payload[32:] for p in link.video)
    result = subprocess.run([ffmpeg, '-hide_banner', '-loglevel', 'error', '-f', 'h264', '-i', 'pipe:0',
                             '-f', 'framehash', '-'], input=raw, capture_output=True, timeout=15)
    assert result.returncode == 0, result.stderr
    assert len([ln for ln in result.stdout.splitlines() if ln and not ln.startswith(b'#')]) == 20
    assert any(s.startswith('VIDEO SENT:') for s in logs)
    assert not any('PICTURE IN GOGGLES' in s for s in logs)


def test_rejected_virtual_flight_waits_without_starting_capture(monkeypatch):
    link, logs, started = FakeLink(reject_sim=True), [], []
    args = eyepiece_pc.parse_args(['--source', 'test'])

    def stop_after_hint(seconds):
        if any('Exit DJI Virtual Flight' in s for s in logs):
            raise KeyboardInterrupt

    monkeypatch.setattr(bridge.time, 'sleep', stop_after_hint)
    with pytest.raises(KeyboardInterrupt):
        bridge.stream_link(link, device_profiles.lookup('zv900'), args, ['encoder'], 100, logs.append,
                           process_factory=lambda *a, **k: started.append(1))
    assert not started and not link.video and link.closed == 1


def test_stock_stream_refuses_goggles3_before_opening_usb():
    link = FakeLink(b'E3T ZV902 AC')
    with pytest.raises(ValueError, match='only for identified'):
        bridge.stream_link(link, device_profiles.lookup('zv902'), None, [], 100)
    assert link.opened == 0 and not link.requests


def test_usb_reconnect_pins_name_port_and_refuses_a_changed_model(monkeypatch):
    monkeypatch.setattr(eyepiece_pc, 'find_ffmpeg', lambda explicit=None: 'ffmpeg')   # not run here
    args = eyepiece_pc.parse_args(['--source', 'test'])
    selected = gc.Connection(device_profiles.lookup('zv900'), goggles(FakeLink()), 'e3t-A', '1-2')
    monkeypatch.setattr(eyepiece_pc, 'working_pipelines', lambda *a, **k: [('test', 'libx264')])
    monkeypatch.setattr(bridge.time, 'sleep', lambda _: None)

    def disconnected(*a, **k):
        raise goggles_usb.UsbGone('fake cable pull')

    monkeypatch.setattr(bridge, 'stream_link', disconnected)
    calls = []

    def reconnect(log, **kwargs):
        calls.append(kwargs)
        return gc.Connection(device_profiles.lookup('zv902'), goggles(FakeLink()))

    monkeypatch.setattr(gc, 'wait_for_connection', reconnect)
    with pytest.raises(SystemExit, match='different goggles model'):
        bridge.run(args, selected, log=lambda _: None)
    assert calls == [{'bus_name': 'e3t-A', 'port': '1-2'}]


def adaptive_processes(monkeypatch, outputs):
    """Paced encoder stand-in: each replacement starts a new H.264 reference chain."""
    started = []

    class Process:
        def __init__(self, command, **kwargs):
            self.command, self.stopped = command, False
            self.stdout, self.stderr = io.BytesIO(), io.BytesIO()
            self.stdout.units = outputs[command[0]]
            started.append(self)

        def poll(self):
            return 0 if self.stopped else None

        def terminate(self):
            self.stopped = True

        def wait(self, timeout):
            return 0

    def read_encoder(stdout, frames, guard, stats, pts):
        try:
            for au in stdout.units:
                frames.put((au, pts.next()), True)
                while frames.items:
                    time.sleep(.001)
        finally:
            frames.close()

    monkeypatch.setattr(eyepiece_pc, 'encoder_reader', read_encoder)
    return Process, started


def test_oversize_automatically_restarts_only_the_encoder(monkeypatch):
    oversized = b'\0\0\0\1\x65' + b'x' * 56_000
    good = b'\0\0\0\1\x65small'
    factory, started = adaptive_processes(monkeypatch, {'large': [oversized] * 3, 'small': [good] * 2})
    link, logs = FakeLink(), []
    args = eyepiece_pc.parse_args(['--frames', '2'])
    count = bridge.stream_link(link, device_profiles.lookup('zv900'), args, ['large'], 50, logs.append,
                               process_factory=factory, retry_commands=[(['small'], 8)])
    assert count == 2 and [p.command for p in started] == [['large'], ['small']]
    assert all(p.stopped for p in started)
    assert link.opened == link.closed == 1
    assert sum(r.command == (11, 26) for r in link.requests) == 1
    assert len(link.video) == 2 and all(p.payload[32:] == good for p in link.video)
    assert any(line.startswith('ADAPTING:') for line in logs)


def test_automatic_size_retries_are_bounded_and_never_send_oversized_video(monkeypatch):
    oversized = b'\0\0\0\1\x65' + b'x' * 56_000
    factory, started = adaptive_processes(monkeypatch, {'large': [oversized] * 3, 'small': [oversized] * 3})
    link = FakeLink()
    args = eyepiece_pc.parse_args([])
    with pytest.raises(bridge.FrameSizeError, match='automatic adjustment'):
        bridge.stream_link(link, device_profiles.lookup('zv900'), args, ['large'], 50, lambda _: None,
                           process_factory=factory, retry_commands=[(['small'], 3)])
    assert len(started) == 2 and all(p.stopped for p in started)
    assert not link.video and link.opened == link.closed == 1
    assert bridge.bitrate_steps(8) == [8, 5, 3]
    assert bridge.bitrate_steps(3) == [3]


def test_stop_then_new_source_waits_for_virtual_flight_to_reopen(monkeypatch):
    args = eyepiece_pc.parse_args(['--source', 'test', '--frames', '3'])
    cmd = bridge.encoder_command(args, real_ffmpeg(), 'test', 'libx264', 50, 8)
    link, started, logs = FakeLink(), [], []

    def factory(*a, **k):
        started.append(1)
        return subprocess.Popen(*a, **k)

    bridge.stream_link(link, device_profiles.lookup('zv900'), args, cmd, 50, logs.append, process_factory=factory)
    # Stock goggles may reject the next session after Stop, until the person
    # leaves Virtual Flight and opens it again.
    link.reject_sim = True

    def log(line):
        logs.append(line)
        if line == bridge.REOPEN_FLIGHT:
            assert len(started) == 1  # second capture has not started yet
            link.reject_sim = False  # user reopened Virtual Flight

    real_sleep = time.sleep
    monkeypatch.setattr(bridge.time, 'sleep', lambda seconds: real_sleep(min(seconds, .005)))
    bridge.stream_link(link, device_profiles.lookup('zv900'), args, cmd, 50, log, process_factory=factory)
    assert bridge.REOPEN_FLIGHT in logs and len(started) == 2
    assert link.opened == link.closed == 2
    assert sum(line.startswith('VIDEO SENT:') for line in logs) == 2


def test_interrupted_window_capture_recovers_without_reopening_usb(monkeypatch):
    good = b'\0\0\0\1\x65small'
    factory, started = adaptive_processes(monkeypatch, {'first': [good], 'recovered': [good] * 2})

    def processes(command, **kwargs):
        first = not started
        p = factory(['first' if first else 'recovered'], **kwargs)
        if first:
            p.stderr = io.BytesIO(b'screen capture stopped: application connection being interrupted')
        return p

    link, logs = FakeLink(), []
    args = eyepiece_pc.parse_args(['--frames', '3'])
    sent = bridge.stream_link(link, device_profiles.lookup('zv900'), args, ['helper'], 50, logs.append,
                              process_factory=processes)
    assert sent == 3 and len(started) == 2
    assert link.opened == link.closed == 1
    assert sum(r.command == (11, 26) for r in link.requests) == 1
    assert any(line.startswith('RECOVERING:') for line in logs)


def test_interrupted_window_capture_retry_has_a_limit(monkeypatch):
    factory, started = adaptive_processes(monkeypatch, {'closed': []})

    def processes(command, **kwargs):
        p = factory(['closed'], **kwargs)
        p.stderr = io.BytesIO(b'screen capture stopped: application connection being interrupted')
        return p

    link = FakeLink()
    args = eyepiece_pc.parse_args([])
    with pytest.raises(eyepiece_pc.StreamError, match='Video capture ended'):
        bridge.stream_link(link, device_profiles.lookup('zv900'), args, ['helper'], 50, lambda _: None,
                           process_factory=processes)
    assert len(started) == 3 and all(p.stopped for p in started)
    assert link.opened == link.closed == 1
