"""Lead 38 integra-measure: `--experimental-integra-native-capture` (orchestrator/integra_native.py).

Off by default, and with it off the bridge path is the one of BASE: the old file (git show BASE) and the new one
run on the same inputs and must give the same commands, texts and log lines. With it on: only the Integra by its
USB bus name, only a monitor at 1920x1080, the Goggles 3 no-resize graph (ddagrab straight into NVENC), the
monitor's mode put back once at the end. No goggles here: the run is simulated (fakes of test_bridge_161_f1c).
"""
import importlib.util
import re
import subprocess
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'orchestrator'))
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import bridge_goggles2 as bridge  # noqa: E402
import integra_native as native  # noqa: E402
import test_bridge_161_f1c as f1c  # noqa: E402

BASE = '836fd75'                     # main before the flag
FLAG = '--experimental-integra-native-capture'
INTEGRA_BUS, PORT = 'DJI Goggles Integra-1ABCDEF', 'Port_#0003.Hub_#0002'


@pytest.fixture(scope='module')
def old(tmp_path_factory):
    """bridge_goggles2.py of BASE, imported under its own name (same helpers: _paths, device_profiles, duml)."""
    src = subprocess.run(['git', '-C', str(ROOT), 'show', '%s:orchestrator/bridge_goggles2.py' % BASE],
                         capture_output=True, check=True).stdout
    path = tmp_path_factory.mktemp('base') / 'bridge_goggles2_base.py'
    path.write_bytes(src)
    spec = importlib.util.spec_from_file_location('bridge_goggles2_base_l38', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.keyframe_expr = bridge.keyframe_expr      # lane 187-small: the key pictures at 0.5 and 1.5 s are meant for every run
    return mod


def simulate(mod, tmp_path, monkeypatch, argv=(), bus='e3t'):
    """run_bridge of `mod` on the fakes of test_bridge_161_f1c (prewarm on, one session, no goggles)."""
    for k in ('SHRAMKO_BRIDGE_ENC', 'SHRAMKO_BRIDGE_F1', 'SHRAMKO_BRIDGE_PREWARM'):
        monkeypatch.delenv(k, raising=False)
    r = types.SimpleNamespace(order=[], logged=[], said=[], started=[], engines=[], prewarms=[], on_frame=[])
    up = types.SimpleNamespace(root=Path('.'), usb=types.SimpleNamespace(UsbTransportError=type('UE', (Exception,), {})),
                               session=types.SimpleNamespace(SessionError=type('SE', (Exception,), {})))

    class Engine:
        def __init__(self, settings, log_path, **kw):
            r.engines.append(self)
            self.settings, self.kw, self.rows = settings, kw, []

        def log(self, event, **fields):
            row = dict(seconds=0.0, event=event, **fields)
            self.rows.append(row)
            return row

        def run(self):
            f1c.default_script(self, r)
    up.engine = types.SimpleNamespace(BridgeEngine=Engine, BridgeSettings=f1c.fake_settings,
                                      encoder_command=f1c.cmd_of, check_encoder=f1c.fake_check_encoder)
    r.up = up
    real_factory = mod.transport_factory

    def factory(*a, **kw):
        r.on_frame.append(kw.get('on_frame'))
        return real_factory(*a, **kw)
    monkeypatch.setattr(mod, 'transport_factory', factory)

    def prewarm_run(cmd, **kw):
        r.prewarms.append(list(cmd))
        return subprocess.CompletedProcess(cmd, 0, '', '')

    def open_inner(dll):
        raise up.usb.UsbTransportError('simulated: no goggles')

    def popen(cmd, **kw):
        r.started.append(list(cmd))
        return types.SimpleNamespace(pid=1)
    dev = dict(bus_name=bus, port=PORT, instance_id='USB\\VID_2CA3&PID_0020\\SIM', code=None, verdict='not_zv902')
    mod.run_bridge(dev, ['--experimental-bridge'] + list(argv), lambda t='': r.said.append(t), r.logged.append,
                   log_dir=tmp_path, up=up, transport=open_inner, process_factory=popen,
                   console_close=lambda on_close: (lambda: None), prewarm_run=prewarm_run)
    return r


def stable(lines):
    """Log lines without the run's own log path (a timestamp) and without this flag's one line; numbers are times
    and per-process counters here (the commands themselves are compared whole)."""
    return [re.sub(r'\d+(\.\d+)?', '#', x) for x in lines if 'bridge-20' not in x and FLAG not in x]


# ---- flag off (and flag on for a device that is not the Integra): the run of BASE, byte for byte -----------------
CMDS = [
    f1c.cmd_of(types.SimpleNamespace(fps=100, bitrate_mbps=32)),
    f1c.cmd_of(types.SimpleNamespace(fps=60, bitrate_mbps=16), frames=1),
    [c.replace('h264_nvenc', 'h264_amf') for c in f1c.cmd_of(types.SimpleNamespace(fps=100, bitrate_mbps=32))],
    [c.replace('ddagrab=output_idx=0', 'gfxcapture=monitor_idx=0') for c in
     f1c.cmd_of(types.SimpleNamespace(fps=100, bitrate_mbps=32))],
]


@pytest.mark.parametrize('mode', ['new', '160', 'new60'])
@pytest.mark.parametrize('k', range(len(CMDS)))
def test_bridge_command_off_is_the_old_one(old, mode, k):
    s = f1c.fake_settings('d', 'f', fps=60 if '60' in ' '.join(CMDS[k]) else 100)
    assert bridge.bridge_command(CMDS[k], s, mode) == old.bridge_command(CMDS[k], s, mode)
    assert bridge.bridge_command(CMDS[k], s, mode, False) == old.bridge_command(CMDS[k], s, mode)


@pytest.mark.parametrize('argv, bus', [((), 'e3t'), ((), INTEGRA_BUS), ((FLAG,), 'e3t'),
                                       ((FLAG,), 'Goggles2-1ABC'), (('--fps=60', FLAG), 'Goggles3-753XN9')])
def test_simulated_run_off_is_the_old_one(old, tmp_path, monkeypatch, argv, bus):
    a = simulate(old, tmp_path / 'old', monkeypatch, argv, bus)
    b = simulate(bridge, tmp_path / 'new', monkeypatch, argv, bus)
    assert b.started == a.started and b.prewarms == a.prewarms and b.said == a.said
    assert stable(b.logged) == stable(a.logged)
    assert [x['event'] for x in b.engines[0].rows] == [x['event'] for x in a.engines[0].rows]
    flag_lines = [x for x in b.logged if FLAG in x]
    assert flag_lines == ([] if FLAG not in argv else [flag_lines[0]])
    assert all('not used' in x for x in flag_lines)
    assert all('hwdownload' in ' '.join(c) for c in b.started + b.prewarms)


def test_default_off_reads_and_changes_nothing():
    seen = []
    assert native.start([], {'bus_name': INTEGRA_BUS}, None, None, seen.append,
                        monitor=lambda log: seen.append('monitor'), switch=lambda a, log: seen.append('switch')) is None
    assert native.start(['--experimental-bridge', '--goggles2-consent'], {'bus_name': INTEGRA_BUS}, None, None,
                        seen.append, monitor=lambda log: seen.append('monitor')) is None
    assert seen == []


# ---- the launcher: accepted only next to --experimental-bridge ---------------------------------------------------
def test_launcher_accepts_the_flag_only_with_the_bridge_flag():
    import shramko_goggles_link as sl
    assert sl.INTEGRA_NATIVE_FLAG == native.FLAG == FLAG
    assert sl.check_argv([FLAG]) == FLAG                          # never reaches a Goggles 3 or N3 run
    assert sl.check_argv(['--experimental-n3-stream', FLAG]) == FLAG
    assert sl.check_argv(['--experimental-bridge', FLAG]) is None


def test_goggles3_and_n3_paths_never_read_it():
    hits = sorted(p.relative_to(ROOT).as_posix() for p in ROOT.rglob('*.py')
                  if '_upstream' not in p.parts and 'tests' not in p.parts and 'integra-measure' not in p.parts
                  and (FLAG in p.read_text(encoding='utf-8', errors='replace')
                       or 'import integra_native' in p.read_text(encoding='utf-8', errors='replace')))
    # screen_region (#41) names the flag only to refuse it next to --region
    assert hits == ['orchestrator/bridge_goggles2.py', 'orchestrator/integra_native.py',
                    'orchestrator/screen_region.py', 'shramko_goggles_link.py']


# ---- the Integra only, by its USB bus name -----------------------------------------------------------------------
ZV901 = bridge.Identity('ZV901', 'E3T ZV901 sim')
ZV900 = bridge.Identity('ZV900', 'E3T ZV900 sim')


@pytest.mark.parametrize('bus, identity, ok', [
    (INTEGRA_BUS, None, True),
    ('e3t-1ABCDEF', ZV901, True),
    ('e3t-1ABCDEF', None, False),
    ('e3t-1ABCDEF', ZV900, False),
    ('Goggles3-753XN9N702FSPF', ZV901, False),
    ('DJI Goggles 2-1ABC', ZV901, False),
    ('Goggles N3-1ABC', ZV901, False),
    ('', ZV901, False),
])
def test_only_the_integra_by_bus_name(bus, identity, ok):
    assert native.integra_device({'bus_name': bus}, identity)[0] is ok


class Hold:
    def __init__(self):
        self.restored = 0

    def restore(self):
        self.restored += 1


def fake_switch(at_target, seen):
    def switch(args, log):
        seen.append(('switch', args.match_display, args.display.name))
        args.web360_display_hold = Hold()
        args.match_display_ok = at_target
        return at_target
    return switch


class Out(int):
    def __new__(cls, idx, name='\\\\.\\DISPLAY1', device_args=()):
        o = super().__new__(cls, idx)
        o.name, o.device_args = name, list(device_args)
        return o


@pytest.mark.parametrize('at_target', [True, False])
def test_switch_is_the_goggles3_auto_switch_and_is_put_back_once(at_target):
    seen = []
    n = native.start([FLAG], {'bus_name': INTEGRA_BUS}, None, types.SimpleNamespace(display_index=0), seen.append,
                     monitor=lambda log: Out(0), switch=fake_switch(at_target, seen))
    assert n.ok is at_target and seen[0] == ('switch', 'auto', '\\\\.\\DISPLAY1')
    n.end()
    n.end()
    assert n.hold.restored == 1


@pytest.mark.parametrize('out', [Out(1), Out(0, device_args=['-init_hw_device', 'd3d11va=dda:1']), Out(0, name='')])
def test_another_monitor_than_the_grabbed_one_is_never_switched(out):
    seen = []
    n = native.start([FLAG], {'bus_name': INTEGRA_BUS}, None, types.SimpleNamespace(display_index=0), seen.append,
                     monitor=lambda log: out, switch=fake_switch(True, seen))
    assert n.ok is False and seen == []


def test_not_the_integra_reads_no_monitor():
    seen = []
    n = native.start([FLAG], {'bus_name': 'Goggles3-753XN9'}, ZV901, None, seen.append,
                     monitor=lambda log: seen.append('monitor'))
    assert n.ok is False and seen == [] and 'another model' in n.reason


def test_a_failing_monitor_read_keeps_the_usual_chain():
    def boom(log):
        raise OSError('no DXGI')
    n = native.start([FLAG], {'bus_name': INTEGRA_BUS}, None, None, print, monitor=boom)
    assert n.ok is False and 'no DXGI' in n.reason


# ---- the graph: the Goggles 3 no-resize chain, only for ddagrab + NVENC --------------------------------------------
def test_native_graph_is_ddagrab_straight_into_nvenc():
    s = f1c.fake_settings('d', 'f')
    cmd = bridge.bridge_command(CMDS[0], s, 'new', True)
    graph = cmd[cmd.index('-filter_complex') + 1]
    assert graph == 'ddagrab=output_idx=0:framerate=100:draw_mouse=1:video_size=1920x1080,null[v]'
    assert 'hwdownload' not in ' '.join(cmd) and cmd[cmd.index('-map') + 1] == '[v]'
    off = bridge.bridge_command(CMDS[0], s, 'new')
    assert [c for c in cmd if c != graph] == [c for c in off if 'ddagrab=' not in c]   # only the graph differs
    for k in (2, 3):                                     # AMF, gfxcapture: unchanged
        assert bridge.bridge_command(CMDS[k], s, 'new', True) == bridge.bridge_command(CMDS[k], s, 'new')
    assert bridge.bridge_command(CMDS[0], s, '160', True) == CMDS[0]


def test_simulated_integra_run_with_the_flag(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(native, 'primary_monitor', lambda log: Out(0))
    monkeypatch.setattr(native, 'match_switch', fake_switch(True, seen))
    holds = []
    real_start = native.start

    def start(*a, **kw):
        n = real_start(*a, **kw)
        holds.append(n.hold)
        return n
    monkeypatch.setattr(native, 'start', start)
    r = simulate(bridge, tmp_path, monkeypatch, (FLAG,), INTEGRA_BUS)
    assert seen and r.started and r.prewarms
    for c in r.started + r.prewarms:                    # the encoder test runs the exact session graph
        assert ('ddagrab=output_idx=0:framerate=100:draw_mouse=1:video_size=1920x1080,null[v]' in c
                and 'hwdownload' not in ' '.join(c))
    assert any(FLAG in x and 'not measured' in x for x in r.logged)
    assert holds[0].restored == 1                       # put back when the run returned


# ---- review 38 (adversary): findings M1, M2 and the interrupted switch ---------------------------------------------
def test_native_grab_never_gives_the_goggles_another_frame_size():
    """M1: the copy chain scales and pads to 1920x1080 at every ffmpeg start; the no-resize graph has no scale, and
    `native.ok` is decided once, before the run. Every native command pins ddagrab's grab to 1920x1080, so a monitor
    whose mode changed later (by hand, a hotplug) before an engine restart of ffmpeg never streams 4K to the
    Integra's own receiver (larger: a 1920x1080 crop; smaller: ddagrab does not start)."""
    s = f1c.fake_settings('d', 'f')
    for cmd in (CMDS[0], CMDS[1]):
        on = bridge.bridge_command(cmd, s, 'new', True)
        src = on[on.index('-filter_complex') + 1].split(',')[0]
        assert src.startswith('ddagrab=') and src.endswith(':video_size=1920x1080')
    assert 'video_size' not in ' '.join(bridge.bridge_command(CMDS[0], s, 'new'))      # the off path: as BASE


def test_settings_without_the_native_graph_say_not_used(tmp_path, monkeypatch):
    """M2: the encoder test of the native graph failed twice and the spare capture (gfxcapture) passed, or the other
    encoder did: the session has no no-resize graph, so the run log's last flag line must not say it is applied
    (else the harness counts B as the native chain and compares gfxcapture with ddagrab)."""
    seen = []
    monkeypatch.setattr(native, 'primary_monitor', lambda log: Out(0))
    monkeypatch.setattr(native, 'match_switch', fake_switch(True, seen))
    real_cmd = f1c.cmd_of
    monkeypatch.setattr(f1c, 'cmd_of', lambda s, frames=0: [
        c.replace('ddagrab=output_idx=0', 'gfxcapture=monitor_idx=0') if s.capture == 'gfxcapture' else c
        for c in real_cmd(s, frames)])
    spare = f1c.fake_settings('d', 'f', capture='gfxcapture')
    monkeypatch.setattr(bridge, 'choose_settings', lambda *a, **kw: (spare, dict(result='ok')))
    r = simulate(bridge, tmp_path, monkeypatch, (FLAG,), INTEGRA_BUS)
    lines = [x for x in r.logged if FLAG in x]
    assert seen and 'NVENC takes the captured picture' in lines[0]
    assert 'not used' in lines[-1] and 'gfxcapture' in lines[-1]
    assert r.started and all('null[v]' not in ' '.join(c) for c in r.started)


@pytest.mark.parametrize('where, exc', [('prewarm', 'BridgeError'), ('prewarm', 'KeyboardInterrupt'),
                                        ('engine', 'RuntimeError'), ('engine', 'KeyboardInterrupt')])
def test_the_mode_is_put_back_once_on_every_failed_or_stopped_run(tmp_path, monkeypatch, where, exc):
    """The encoder test fails or is stopped (first try block), the engine fails or Ctrl+C (second): the run's own
    finally puts the monitor's mode back exactly once (the DisplayHold's atexit / console belts stay as well)."""
    seen, holds = [], []
    monkeypatch.setattr(native, 'primary_monitor', lambda log: Out(0))
    monkeypatch.setattr(native, 'match_switch', fake_switch(True, seen))
    real_start = native.start
    monkeypatch.setattr(native, 'start', lambda *a, **kw: holds.append(real_start(*a, **kw)) or holds[-1])
    error = bridge.BridgeError('simulated') if exc == 'BridgeError' else (
        KeyboardInterrupt() if exc == 'KeyboardInterrupt' else RuntimeError('simulated capture end'))

    def boom(*a, **kw):
        raise error
    if where == 'prewarm':
        monkeypatch.setattr(bridge, 'choose_settings', boom)
    else:
        monkeypatch.setattr(f1c, 'default_script', boom)
    try:
        simulate(bridge, tmp_path, monkeypatch, (FLAG,), INTEGRA_BUS)
    except (bridge.BridgeError, KeyboardInterrupt):
        pass
    assert seen and holds[0].ok and holds[0].hold.restored == 1


def test_an_interrupted_switch_puts_the_mode_back():
    """Ctrl+C inside the monitor switch: `start` never returned a NativeCapture, so run_bridge's finally had nothing
    to restore; the hold made inside the switch is put back before the interrupt goes on up."""
    made = []

    def switch(args, log):
        args.web360_display_hold = Hold()
        made.append(args.web360_display_hold)
        raise KeyboardInterrupt
    with pytest.raises(KeyboardInterrupt):
        native.start([FLAG], {'bus_name': INTEGRA_BUS}, None, types.SimpleNamespace(display_index=0), print,
                     monitor=lambda log: Out(0), switch=switch)
    assert made[0].restored == 1
