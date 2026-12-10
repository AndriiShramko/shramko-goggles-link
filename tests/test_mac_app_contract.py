"""The Mac app (mac-app/) and the core of this repository fit together: no goggles, no adb, no Swift needed.

The app's helper (mac-app/backend) calls our modules; the Swift window only reads its JSON lines. This file fails when
one side changes without the other: a name or a parameter of the core, the order of the goggles-safety steps, the
error codes and states the window knows. The helper's own tests run here too.
"""
import ast
import inspect
import io
import json
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / 'mac-app'
BACKEND = APP / 'backend'
sys.path.insert(0, str(BACKEND))

import deadman  # noqa: E402
import deploy_goggles3  # noqa: E402
import device_profiles  # noqa: E402
import eyepiece_pc  # noqa: E402
import gl_backend  # noqa: E402
import gl_capture  # noqa: E402
import gl_events  # noqa: E402
import gl_session  # noqa: E402
import goggles_usb  # noqa: E402
import instance_guard  # noqa: E402
import service_mode  # noqa: E402
import tinkerglass_guard  # noqa: E402

MODULES = dict(deploy=deploy_goggles3, deadman=deadman, device_profiles=device_profiles, eyepiece_pc=eyepiece_pc,
               goggles_usb=goggles_usb, service_mode=service_mode, tinkerglass_guard=tinkerglass_guard)
# everything of the deploy module the helper may use; anything else that reaches the goggles needs a review first
DEPLOY_ALLOWED = {'SESSION', 'Adb', 'find_adb', 'deploy', 'stop_receiver', 'uninstall', 'read_health',
                  'SelinuxWriteMismatch', 'TmpRefused', 'UninstallFailed', 'UNINSTALL_TMP_REFUSED_TEXT'}
SWIFT = {p: p.read_text(encoding='utf-8') for p in sorted((APP / 'app' / 'Sources').rglob('*.swift'))}


def _trees():
    return {p.name: ast.parse(p.read_text(encoding='utf-8')) for p in sorted(BACKEND.glob('gl_*.py'))}


def _core_name(node, aliases):
    """'deploy.deploy' for `deps.deploy.deploy`, `deploy.deploy` (a local alias) ... else None."""
    if not isinstance(node, ast.Attribute):
        return None
    base = node.value
    if isinstance(base, ast.Attribute) and isinstance(base.value, ast.Name) and base.value.id == 'deps':
        return (base.attr, node.attr) if base.attr in MODULES else None
    if isinstance(base, ast.Name) and base.id in aliases:
        return aliases[base.id], node.attr
    return None


def _core_uses():
    """Every (module, attribute, call or None) of the core the helper uses."""
    for name, tree in _trees().items():
        for fn in (n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)):
            aliases = {t.id: v.attr for a in ast.walk(fn) if isinstance(a, ast.Assign) for t, v in
                       [(a.targets[0], a.value)] if isinstance(t, ast.Name) and isinstance(v, ast.Attribute)
                       and isinstance(v.value, ast.Name) and v.value.id == 'deps' and v.attr in MODULES}
            calls = {id(c.func): c for c in ast.walk(fn) if isinstance(c, ast.Call)}
            for node in ast.walk(fn):
                use = _core_name(node, aliases)
                if use:
                    yield name, use[0], use[1], calls.get(id(node))


def test_every_name_of_the_core_the_helper_uses_exists():
    uses = {(m, a) for _f, m, a, _c in _core_uses()}
    assert {('deploy', 'deploy'), ('deploy', 'stop_receiver'), ('eyepiece_pc', 'run'), ('deadman', 'install'),
            ('service_mode', 'reach')} <= uses                     # the scan sees the real code
    assert not [f'{m}.{a}' for m, a in sorted(uses) if not hasattr(MODULES[m], a)]


def test_every_call_into_the_core_fits_its_signature():
    checked = []
    for where, m, a, call in _core_uses():
        target = getattr(MODULES[m], a)
        if call is None or not callable(target):
            continue
        try:
            inspect.signature(target).bind(*[None] * len(call.args), **{k.arg: None for k in call.keywords})
        except TypeError as e:
            pytest.fail(f'{where}:{call.lineno} {m}.{a}: {e}')
        checked.append(a)
    assert len(checked) >= 12
    inspect.signature(instance_guard.acquire).bind(log=None)
    inspect.signature(goggles_usb.Goggles.open).bind()


def test_the_helper_reaches_the_goggles_only_through_the_reviewed_functions():
    used = {a for _f, m, a, _c in _core_uses() if m == 'deploy'}
    assert used <= DEPLOY_ALLOWED, used - DEPLOY_ALLOWED
    for name, tree in _trees().items():
        imported = {a.name.split('.')[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        assert not imported & {'subprocess', 'socket', 'ctypes'}, name
        adb = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)
               and isinstance(n.value, ast.Name) and n.value.id == 'adb'}
        assert adb <= {'find_goggles'}, (name, adb)
    runs_a_program = [p.name for p, text in SWIFT.items() if re.search(r'\bProcess\(\)|posix_spawn|NSTask', text)]
    # the helper, and in SystemProbes.swift the app itself once more (macOS applies a new permission at a start)
    assert runs_a_program == ['BackendProcess.swift', 'SystemProbes.swift']
    assert not [p.name for p, text in SWIFT.items() if re.search(r'IOUSB\w*Interface|USBDeviceOpen|DeviceRequest', text)]


def test_the_window_knows_every_state_and_error_code():
    events = (APP / 'app/Sources/GogglesLinkCore/BackendEvent.swift').read_text(encoding='utf-8')
    enum = events[events.index('enum BackendState'):]
    enum = enum[:enum.index('}')]
    states = {raw or name for name, raw in re.findall(r'case (\w+)(?: = "(\w+)")?', enum)}
    assert states == set(gl_events.STATES)
    helped = set(re.findall(r'case "(\w+)":', (APP / 'app/Sources/GogglesLinkCore/Guidance.swift').read_text(
        encoding='utf-8')))
    assert helped == set(gl_events.ERROR_CODES) - {'internal'}
    raised = {n.args[0].value for tree in _trees().values() for n in ast.walk(tree) if isinstance(n, ast.Call)
              and ast.unparse(n.func).endswith('Fatal') and n.args and isinstance(n.args[0], ast.Constant)}
    assert raised | set(service_mode.Refused.CODES) <= set(gl_events.ERROR_CODES)


def test_a_start_waits_until_the_last_helper_has_ended():
    """The helper's `exit` event comes before its process ends; a start in between lost the new helper's handle, and
    Stop did nothing. (Swift, so the check is of the text: both ways to start ask isIdle.)"""
    model = (APP / 'app/Sources/GogglesLink/AppModel.swift').read_text(encoding='utf-8')
    assert 'var isIdle: Bool { !snapshot.isRunning && backend == nil }' in model
    for start in ('var canStart: Bool {', 'func uninstallReceiver() {'):
        assert 'isIdle' in model[model.index(start):].split('\n    }\n')[0], start


# -- the helper's flow: our real modules, faked only where they touch USB and adb ---------------------------------
class Goggles:
    driver, adb_mode, links = 'libusb-1.0', False, ()

    def __init__(self, did):
        self.did = did

    def detect(self):
        self.did.append('detect')
        return dict(model='DJI Goggles 3', device_id='zv902', firmware='01.00.1600', handshake_ok=True)

    def enable(self, log=print):
        self.did.append('enable')
        return True


class Adb:
    def __init__(self, did):
        self.did, self.asked = did, 0

    def online(self):
        self.did.append('adb')
        self.asked += 1
        if self.asked > 1:                   # not yet in service mode at the first question
            self.serial, self.transport = 'serial', '1'
        return self.asked > 1

    def product_of(self, serial, transport=None):
        return deploy_goggles3.GOGGLES3_PRODUCT      # the Stop's one question to goggles that still answer

    def find_goggles(self):
        return [('serial', '1')]


@pytest.fixture
def flow(monkeypatch):
    did = []
    session = dict(deploy_goggles3.SESSION)
    monkeypatch.setattr(deploy_goggles3, 'SESSION', session)
    monkeypatch.setattr(goggles_usb.Goggles, 'open', classmethod(lambda cls, *a, **k: Goggles(did)))
    monkeypatch.setattr(tinkerglass_guard, 'present', lambda g=None, log=None: did.append('tinkerglass'))
    monkeypatch.setattr(deadman, 'progress', lambda: None)

    def deploy(adb, log=print, warn=None, buttons=False):
        did.append('deploy')
        session['receiver_started'] = True

    def stop_receiver(adb, log=print, warn=None):
        did.append('stop_receiver')
        session['receiver_started'] = False

    monkeypatch.setattr(deploy_goggles3, 'deploy', deploy)
    monkeypatch.setattr(deploy_goggles3, 'stop_receiver', stop_receiver)
    deps = gl_session.Deps(sleep=lambda s: None, shield=lambda: did.append('shield'), **{
        k: MODULES[k] for k in ('goggles_usb', 'deploy', 'eyepiece_pc', 'deadman', 'device_profiles', 'service_mode',
                                'tinkerglass_guard')})
    out = io.StringIO()
    return SimpleNamespace(did=did, deps=deps, adb=Adb(did), out=out, emitter=gl_events.Emitter(out),
                           events=lambda: [json.loads(x) for x in out.getvalue().splitlines()])


def _stats_line():
    w = dict(lat_p50_ms=21.0, lat_p95_ms=33.0, shown_fps=98.0)
    return 'send  99.0 fps avg | 40.0 Mbit/s | shown 300 dropped 0 decode 900us' + eyepiece_pc.stats_tail(
        dict(send_fps=99.5, paused=False), w)


def test_one_start_is_one_session_with_the_checked_stop(flow, monkeypatch):
    def run(args, log=print):
        flow.did.append('run')
        assert (args.source, args.headtrack, args.framing, args.web360, args.play360) == (
            'desktop', True, 'annexb', None, None)
        args.on_stats(_stats_line())
        args.on_picture('avfoundation', 'h264_videotoolbox', 100, {'shown': 30})
        args.on_stop()                       # eyepiece_pc.run does so before it raises
        raise eyepiece_pc.GogglesLost('the goggles stopped answering (x)', cause='connection closed')

    monkeypatch.setattr(eyepiece_pc, 'run', run)
    with pytest.raises(gl_session.Fatal) as e:
        gl_session.run_stream(flow.deps, flow.adb, gl_session.StreamOptions(sender_args=('--zoom', '1.5')), flow.emitter)
    assert e.value.code == 'goggles_lost'
    assert [d for d in flow.did if d != 'shield'] == [
        'tinkerglass', 'adb', 'detect', 'enable', 'adb', 'deploy', 'run', 'stop_receiver']
    events = flow.events()
    assert [x['state'] for x in events if x['event'] == 'state'] == [
        'enabling_service', 'waiting_adb', 'deploying', 'starting_stream', 'streaming', 'stopping', 'stopped']
    stats = next(x for x in events if x['event'] == 'stats')
    assert (stats['send_fps'], stats['lat_p50_ms'], stats['lat_p95_ms'], stats['shown_fps']) == (99.5, 21.0, 33.0, 98.0)


@pytest.mark.parametrize('problem, code', [
    (deploy_goggles3.TmpRefused('facts'), 'deploy_refused'),
    (deploy_goggles3.SelinuxWriteMismatch('read-back differs'), 'deploy_safety_stop'),
    (deploy_goggles3.VendorRefused('dm device'), 'deploy_failed')])
def test_a_refused_setup_is_never_tried_again(flow, monkeypatch, problem, code):
    def deploy(adb, log=print, warn=None, buttons=False):
        flow.did.append('deploy')
        raise problem

    monkeypatch.setattr(deploy_goggles3, 'deploy', deploy)
    with pytest.raises(gl_session.Fatal) as e:
        gl_session.run_stream(flow.deps, flow.adb, gl_session.StreamOptions(), flow.emitter)
    assert e.value.code == code and flow.did.count('deploy') == 1


def test_tinkerglass_stops_every_command_before_adb_and_duml_packets(flow, monkeypatch):
    monkeypatch.setattr(tinkerglass_guard, 'present', lambda g=None, log=None: True)
    for start in (lambda: gl_session.run_stream(flow.deps, flow.adb, gl_session.StreamOptions(), flow.emitter),
                  lambda: gl_session.run_uninstall(flow.deps, flow.adb, flow.emitter),
                  lambda: gl_session.run_detect(flow.deps, flow.emitter)):
        with pytest.raises(gl_session.Fatal) as e:
            start()
        assert e.value.code == 'tinkerglass' and str(e.value) == tinkerglass_guard.GUARD_TEXT
    assert not set(flow.did) & {'adb', 'detect', 'enable', 'deploy', 'stop_receiver'}


# -- the app's capture in place of ffmpeg's ------------------------------------------------------------------------
@pytest.fixture
def captured(monkeypatch):
    monkeypatch.setattr(eyepiece_pc, 'encoder_command', eyepiece_pc.encoder_command)       # put back afterwards
    gl_capture.install(eyepiece_pc, gl_capture.Capture(helper='/App/gl-capture'), lambda line: None)
    commands = []
    monkeypatch.setattr(eyepiece_pc, '_probe_run', lambda cmd: (commands.append(cmd), (True, ''))[1])
    return commands


def test_the_app_captures_where_the_sender_would_start_ffmpeg(captured):
    ok, _why = eyepiece_pc.probe('ffmpeg', 'desktop', 'avfoundation', 'h264_videotoolbox', 50, 0)
    assert ok and captured[0][:2] == ['/App/gl-capture', 'stream'] and '--discard' in captured[0]
    args = eyepiece_pc.parse_args(gl_session.sender_argv(gl_session.StreamOptions(
        sender_args=('--keyframe-interval', '0.5'))))
    cmd = eyepiece_pc.encoder_command('ffmpeg', args.source, 100, args.mbit, args.display, args.keyframe_seconds,
                                      encoder='h264_videotoolbox', capture='avfoundation', zoom=args.zoom,
                                      framing=args.framing, vbv_ms=0, cap_steps=1, size_lines=False)
    assert cmd[0] == '/App/gl-capture' and cmd[cmd.index('--keyframe-seconds') + 1] == '1'


def test_the_test_picture_and_the_processor_encoder_stay_with_ffmpeg(captured):
    eyepiece_pc.probe('ffmpeg', 'test', 'avfoundation', 'h264_videotoolbox', 50, 0)
    eyepiece_pc.probe('ffmpeg', 'desktop', 'avfoundation', 'libx264', 50, 0)
    assert [c[0] for c in captured] == ['ffmpeg', 'ffmpeg']


def test_a_closed_window_ends_the_session_at_the_first_word_of_the_sender(flow, monkeypatch):
    """The sender itself would start the capture again and again and then try ffmpeg, which grabs the whole screen."""
    assert f'windowClosed = "{gl_capture.WINDOW_CLOSED_LINE}"' in (
        APP / 'app/Sources/GogglesLinkCore/CaptureOptions.swift').read_text(encoding='utf-8')
    sessions = []

    def session(args, ffmpeg, capture, encoder, fps):
        sessions.append(encoder)
        return dict(reason='ended', shown=500, sent=500, err='gl-capture: ' + gl_capture.WINDOW_CLOSED_LINE)

    def run(args, log=print):
        return eyepiece_pc._stream_one(args, 'ffmpeg', 'avfoundation', 'h264_videotoolbox',
                                       dict(sent=0, shown=0, sessions=0), [], log)

    monkeypatch.setattr(eyepiece_pc, 'session', session)
    monkeypatch.setattr(eyepiece_pc, 'run', run)
    with pytest.raises(gl_session.Fatal) as e:
        gl_session.run_stream(flow.deps, flow.adb, gl_session.StreamOptions(), flow.emitter)
    assert e.value.code == 'window_closed' and sessions == ['h264_videotoolbox']
    assert flow.did.count('stop_receiver') == 1


def test_one_window_is_never_grabbed_by_ffmpeg(monkeypatch):
    monkeypatch.setattr(eyepiece_pc, 'encoder_command', eyepiece_pc.encoder_command)
    gl_capture.install(eyepiece_pc, gl_capture.Capture(helper='/App/gl-capture', window=7), lambda line: None)
    commands = []
    monkeypatch.setattr(eyepiece_pc, '_probe_run', lambda cmd: (commands.append(cmd), (True, ''))[1])
    for encoder in ('h264_videotoolbox', 'libx264'):
        eyepiece_pc.probe('ffmpeg', 'desktop', 'avfoundation', encoder, 50, 0)
    assert [c[:4] for c in commands] == [['/App/gl-capture', 'stream', '--window', '7']] * 2


# -- the people and the pages ---------------------------------------------------------------------------------------
def test_the_window_opens_the_pages_the_windows_program_opens_and_asks_the_same_list():
    from gui import community, jsapi
    core = APP / 'app/Sources/GogglesLinkCore'
    pages = dict(re.findall(r'case (\w+) =\s+"(https://[^"]+)"', (core / 'ProjectLink.swift').read_text(encoding='utf-8')))
    same = dict(author='author', startHere='start_here', contributing='contributing', roadmap='roadmap',
                receivePlan='recv_plan', receivePrompt='recv_prompt', analogProject='analog_repo',
                analogTasks='analog_issues', analogJoin='analog_join', ranking='contributors', discord='discord')
    assert {k: pages[k] for k in same} == {k: community.LINKS[v] for k, v in same.items()}
    feed = (core / 'CommunityFeed.swift').read_text(encoding='utf-8')
    assert tuple(re.findall(r'"(https://[^"]+)"', feed)) == jsapi.COMMUNITY_FEED_URLS
    assert 'gui/ui/community/snapshot.json' in (APP / 'scripts/build_app.sh').read_text(encoding='utf-8')


# -- where things are ----------------------------------------------------------------------------------------------
def test_the_core_is_this_repository(monkeypatch):
    monkeypatch.delenv('GL_UPSTREAM', raising=False)
    assert gl_backend.upstream_root() == ROOT
    marker = re.search(r'marker: "(orchestrator/[\w.]+)"',
                       (APP / 'app/Sources/GogglesLinkCore/Toolchain.swift').read_text(encoding='utf-8'))
    assert (ROOT / marker.group(1)).is_file()
    assert not (APP / 'upstream.sha256').exists()


def test_the_helpers_own_tests_pass():
    r = subprocess.run([sys.executable, '-X', 'utf8', '-m', 'unittest', '-q'], cwd=BACKEND / 'tests',
                       capture_output=True, text=True, encoding='utf-8', timeout=180)
    assert r.returncode == 0 and 'Ran ' in r.stderr, r.stderr[-3000:]
