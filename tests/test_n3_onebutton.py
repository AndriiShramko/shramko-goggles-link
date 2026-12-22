"""Lane 181-n3-onebutton: the N3 analog Try behind one start (fakes only; no goggles on this PC).

Item 1: DJI Assistant 2 is closed before the N3 activation, as on the Goggles 3 path.
Item 2: temp-root (n3_adb) -> the analog package's Try, one start, with the full rollback.
Item 3: firmware preflight: 01.00.0900 only; 1000+ is told the DJI Assistant 2 downgrade is the user's own step.
Item 4: zv300 stays `refused` in device_profiles until an owner confirms the picture (analog issue #73).
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))   # the repo root, for shramko_goggles_link
import shramko_goggles_link as sl                                             # noqa: E402
import device_profiles                                                       # noqa: E402
import n3_adb                                                                 # noqa: E402
import n3_firmware                                                            # noqa: E402
import n3_onebutton                                                           # noqa: E402
import deadman                                                                # noqa: E402
import duml                                                                   # noqa: E402


@pytest.fixture(autouse=True)
def dead_man(monkeypatch):
    """Review F1: the launcher's dead man is recorded, not installed (no console or signal handler in a test run)."""
    got = []
    monkeypatch.setattr(deadman, 'install', lambda adb, **k: got.append(k))
    return got

ASSISTANT = [(7, 'DJI Assistant 2.exe', r'C:\Program Files\DJI Product\DJI Assistant 2\DJI Assistant 2.exe')]


# ---- item 1: DJI Assistant 2 before the N3 activation -----------------------------------------------
def test_the_one_button_runs_behind_the_same_assistant_gate_as_every_n3_mode(monkeypatch):
    # Item 1 was done on 14.12 (2d7f0895): main() runs assistant_gate before every N3 mode. The one-button flag
    # is in that list too, so with DJI Assistant 2 open and nobody to ask, nothing of the N3 chain runs.
    import winpnp
    monkeypatch.setattr(winpnp, 'dji_assistant_processes', lambda: list(ASSISTANT))
    closed = []
    monkeypatch.setattr(winpnp, 'close_dji_assistant', lambda *a, **k: closed.append(1) or 'window')
    monkeypatch.setattr(winpnp, 'is_admin', lambda: False)
    for name in ('say', 'log_only', 'start_log', 'show_start_notice', 'feedback_start', 'environment_report',
                 'update_check_at_start', 'display_check_at_start', 'sim_cap_leftover'):
        monkeypatch.setattr(sl, name, lambda *a, **k: '')
    monkeypatch.setattr(sl, 'cli_console', lambda: sl.CONSOLE.update(state='had', stdout=False))
    monkeypatch.setattr(sl, '_stdin_is_console', lambda: False)
    monkeypatch.setattr(sl, 'take_instance_guard', lambda argv: object())
    monkeypatch.setattr(sl, 'take_analog_lock', lambda: None)
    ran = []
    monkeypatch.setattr(sl, 'n3_analog_mode', lambda argv: ran.append(argv) or 0)
    argv = ['--cli', sl.N3_ANALOG_FLAG, '--n3-firmware=01.00.0900', '--analog-package=C:/pkg']
    assert sl.check_argv(argv) is None
    with pytest.raises(sl.AssistantOpen):
        sl.main(argv)
    assert ran == [] and closed == []


# ---- item 3: the firmware preflight ---------------------------------------------------------------------
def test_the_one_button_preflight_allows_0900_only():
    assert n3_firmware.onebutton_refusal('01.00.0900') is None
    assert n3_firmware.onebutton_refusal('v01.00.09.00') is None
    for fw in ('01.00.0400', '01.00.0600', '', None, 'nonsense'):
        text = n3_firmware.onebutton_refusal(fw)
        assert text and '01.00.0900' in text and 'Nothing was changed' in text
        assert 'downgrade' not in text


@pytest.mark.parametrize('fw', ['01.00.1000', '01.00.1100', '01.00.1300', '01.00.14.00'])
def test_1000_and_newer_are_told_the_downgrade_is_their_own_step(fw):
    text = n3_firmware.onebutton_refusal(fw)
    assert text.isascii()
    assert 'one-time downgrade to 01.00.0900 in DJI Assistant 2 is your own step' in text
    assert 'never changes the goggles\' firmware' in text and 'Nothing was changed on the goggles' in text
    assert n3_firmware.DOWNGRADE_TEXT in n3_firmware.gate_refusal(fw)       # the other N3 paths say it too
    assert n3_firmware.DOWNGRADE_TEXT not in n3_firmware.gate_refusal('01.00.0500')


def test_a_1300_one_button_start_touches_nothing(monkeypatch):
    touched = []
    monkeypatch.setattr(n3_adb, 'run', lambda **k: touched.append('n3_adb') or 0)
    import deploy_goggles3
    monkeypatch.setattr(deploy_goggles3, 'find_adb', lambda **k: touched.append('adb') or 'adb')
    said = []
    monkeypatch.setattr(sl, 'say', said.append)
    assert sl.n3_analog_mode([sl.N3_ANALOG_FLAG, '--n3-firmware=01.00.1300', '--analog-package=C:/x']) == 1
    assert touched == []
    assert 'your own step' in '\n'.join(said)


# ---- item 2: one start chains temp-root to the analog package's Try -------------------------------------
class Chain:
    """Records every step of n3_onebutton.run in order; the goggles answer as an N3 on 01.00.0900."""
    def __init__(self, product='e3t_zv300', build='29024', kept=(), activate=0, connect=True, try_rc=0,
                 try_raises=None):
        self.calls, self.cmds = [], []
        self.props = {'ro.build.product': product, 'ro.build.version.incremental': build,
                      'service.adb.root': '0', 'service.adb.tcp.port': '', 'init.svc.adbd': 'stopped'}
        self._kept, self._activate, self._connect = list(kept), activate, connect
        self._try_rc, self._try_raises = try_rc, try_raises

    def shot(self, cmd):
        self.cmds.append(cmd)
        if cmd.startswith('getprop '):
            return self.props.get(cmd.split()[1], '') + '\n'
        self.calls.append('shot:' + cmd)
        return ''

    def kwargs(self):
        rec = self.calls.append

        def analog_try(serial, inc):
            rec('try %s %s' % (serial, inc))
            if self._try_raises:
                raise self._try_raises
            return self._try_rc
        return dict(log=lambda _t: None,
                    activate=lambda fw: rec('activate ' + fw) or self._activate,
                    shot=self.shot,
                    kept=lambda shot: rec('kept') or self._kept,
                    adb_connect=lambda serial: rec('connect ' + serial) or self._connect,
                    adb_disconnect=lambda serial: rec('disconnect ' + serial),
                    analog_try=analog_try,
                    analog_end=lambda serial, inc: rec('end %s %s' % (serial, inc)),
                    close_channel=lambda: rec('close'),
                    wait=lambda: rec('wait'))


ROLLBACK = ['end 192.168.60.2:5555 29024', 'disconnect 192.168.60.2:5555',
            'shot:stop adbd; setprop service.adb.root 0; setprop service.adb.tcp.port -1', 'close']


def test_one_start_runs_root_then_the_analog_try_then_the_full_rollback():
    c = Chain()
    assert n3_onebutton.run('01.00.0900', **c.kwargs()) == 0
    assert c.calls == ['activate 01.00.0900', 'kept', 'shot:' + n3_onebutton.ADB_TCP_ON,
                       'connect 192.168.60.2:5555', 'try 192.168.60.2:5555 29024', 'wait'] + ROLLBACK
    assert not any('sys.usb.config' in cmd or 'persist.' in cmd for cmd in c.cmds)     # no composition change


def test_stop_while_analog_runs_ends_it_and_rolls_back():
    c = Chain()
    kw = c.kwargs()

    def stop():
        c.calls.append('wait')
        raise KeyboardInterrupt
    kw['wait'] = stop
    assert n3_onebutton.run('01.00.0900', **kw) == 0
    assert c.calls[-5:] == ['wait'] + ROLLBACK


def test_a_try_that_wrote_outside_the_channels_list_is_ended_and_rolled_back_at_once():
    c = Chain(try_rc=sl.N3_WRITES_RC)
    assert n3_onebutton.run('01.00.0900', **c.kwargs()) == sl.N3_WRITES_RC
    assert 'wait' not in c.calls and c.calls[-4:] == ROLLBACK


def test_the_rollback_restarts_adbd_only_if_it_ran_and_puts_its_own_values_back():
    c = Chain()
    c.props.update({'service.adb.root': '1', 'service.adb.tcp.port': '5037', 'init.svc.adbd': 'running'})
    n3_onebutton.run('01.00.0900', **c.kwargs())
    assert 'shot:stop adbd; setprop service.adb.root 1; setprop service.adb.tcp.port 5037; start adbd' in c.calls
    c = Chain()
    c.props['service.adb.tcp.port'] = '5555; reboot'        # never a device string in a command
    n3_onebutton.run('01.00.0900', **c.kwargs())
    assert not any('reboot' in cmd for cmd in c.cmds if not cmd.startswith('getprop'))


def test_a_stop_during_the_try_still_ends_it_and_rolls_everything_back():
    c = Chain(try_raises=KeyboardInterrupt())
    with pytest.raises(KeyboardInterrupt):
        n3_onebutton.run('01.00.0900', **c.kwargs())
    assert c.calls[-4:] == ['end 192.168.60.2:5555 29024', 'disconnect 192.168.60.2:5555',
                            'shot:stop adbd; setprop service.adb.root 0; setprop service.adb.tcp.port -1', 'close']


@pytest.mark.parametrize('chain,last', [
    (dict(activate=1), 'activate 01.00.0900'),                    # refused / INACTIVE / Code 28: nothing to undo
    (dict(build='31337'), 'close'),                               # not 01.00.0900 in fact: channel closed only
    (dict(product='e3t_zv902'), 'close'),
    (dict(kept=['/vendor/x']), 'close'),                          # Analog FPV Keep on it: nothing changed
])
def test_a_refusal_after_the_preflight_changes_nothing_on_the_goggles(chain, last):
    c = Chain(**chain)
    assert n3_onebutton.run('01.00.0900', **c.kwargs()) != 0
    assert c.calls[-1] == last
    assert not any(call.startswith(('shot:', 'connect', 'try')) for call in c.calls)


def test_no_adb_answer_puts_the_settings_back_and_closes_the_channel():
    c = Chain(connect=False)
    assert n3_onebutton.run('01.00.0900', **c.kwargs()) == 1
    assert not any(call.startswith(('try', 'end')) for call in c.calls)
    assert c.calls[-2:] == ['shot:stop adbd; setprop service.adb.root 0; setprop service.adb.tcp.port -1', 'close']


def test_the_console_one_button_wires_the_assistant_gate_and_the_runner_arguments(monkeypatch, tmp_path):
    pkg = tmp_path / 'pkg'
    pkg.mkdir()
    (pkg / 'analog_cli.py').write_text('# fake\n', encoding='ascii')
    adb = tmp_path / 'adb.exe'
    adb.write_bytes(b'')
    import deploy_goggles3
    from gui import analog_runner as ar
    monkeypatch.setattr(deploy_goggles3, 'find_adb', lambda **k: str(adb))
    monkeypatch.setattr(ar, 'program_command', lambda: ['prog', ar.HIDDEN_FLAG])
    got = {}
    monkeypatch.setattr(n3_onebutton, 'run', lambda fw, **k: got.update(k, fw=fw) or 0)
    assert sl.n3_analog_mode([sl.N3_ANALOG_FLAG, '--n3-firmware=01.00.0900', '--analog-package=%s' % pkg]) == 0
    seen = {}
    monkeypatch.setattr(n3_adb, 'run', lambda **k: seen.update(k) or 0)
    got['activate']('01.00.0900')
    assert seen['firmware'] == '01.00.0900'          # the assistant gate already ran in main() (2d7f0895)
    ran = []

    class _Done:
        returncode = 0
    monkeypatch.setattr(sl.subprocess, 'run', lambda args, **k: ran.append(args) or _Done())
    got['analog_end'](n3_onebutton.SERIAL, '29024')
    args = ran[0]
    assert args[:3] == ['prog', ar.HIDDEN_FLAG, str(pkg)] and args[3] == 'end'
    for want in (['--expect-device', '192.168.60.2:5555'], ['--expect-incremental', '29024'], ['--adb', str(adb)]):
        assert args[args.index(want[0]) + 1] == want[1]
    assert '--no-service-mode' in args and '--accept-risk' in args


def _try_wiring(monkeypatch, tmp_path, declared, wrote):
    """n3_analog_mode's analog_try with a fake CLI run that reports `wrote` in its final JSON (runner-done.json)."""
    import json
    import deploy_goggles3
    from gui import analog_runner as ar
    pkg = tmp_path / 'pkg'
    pkg.mkdir()
    (pkg / 'analog_cli.py').write_text('# fake\n', encoding='ascii')
    adb = tmp_path / 'adb.exe'
    adb.write_bytes(b'')
    wf = tmp_path / 'writes.json'
    wf.write_text(json.dumps(declared), encoding='utf-8')
    monkeypatch.setattr(deploy_goggles3, 'find_adb', lambda **k: str(adb))
    monkeypatch.setattr(ar, 'program_command', lambda: ['prog', ar.HIDDEN_FLAG])
    said = []
    monkeypatch.setattr(sl, 'say', said.append)
    got = {}
    monkeypatch.setattr(n3_onebutton, 'run', lambda fw, **k: got.update(k) or 0)
    sl.n3_analog_mode([sl.N3_ANALOG_FLAG, '--n3-firmware=01.00.0900', '--analog-package=%s' % pkg,
                       '--analog-writes=%s' % wf])
    final = {'contract': 1, 'protocol': 'menu-cli/1', 'verb': 'try', 'ok': True,
             'state': 'temporary_until_power_off', 'result': {'wrote': wrote}}

    class _Done:
        returncode = 0

    def fake_run(args, **k):
        out = Path(args[args.index('--out') + 1])
        (out / ar.DONE_MARKER).write_text(json.dumps({'rc': 0, 'last_stdout': json.dumps(final)}), encoding='utf-8')
        return _Done()
    monkeypatch.setattr(sl.subprocess, 'run', fake_run)
    return got['analog_try'](n3_onebutton.SERIAL, '29024'), '\n'.join(said)


def test_a_try_that_writes_only_what_the_channel_lists_goes_on(monkeypatch, tmp_path):
    rc, _said = _try_wiring(monkeypatch, tmp_path, ['/data/shramko-analog/n3/a.so'], ['/data/shramko-analog/n3/a.so'])
    assert rc == 0


@pytest.mark.parametrize('wrote', [['/data/shramko-analog/n3/a.so', '/data/shramko-analog/n3/extra'],
                                   ['/vendor/bin/x']])
def test_a_try_that_writes_anything_else_is_refused(monkeypatch, tmp_path, wrote):
    rc, said = _try_wiring(monkeypatch, tmp_path, ['/data/shramko-analog/n3/a.so', '/vendor/bin/x'], wrote)
    assert rc == sl.N3_WRITES_RC and sl.N3_WRITES_TEXT in said


# ---- the window's one button (gui/goggles.py n3_analog) -------------------------------------------------
class _Session:
    def __init__(self):
        self.calls = []

    def run_session(self, kind, options):
        self.calls.append((kind, list(options)))
        return {'ok': True, 'kind': kind}


class _Panel:
    def __init__(self, folder):
        self.folder, self.asked = folder, 0

    def n3_package(self):
        self.asked += 1
        return {'folder': self.folder, 'writes': ['/data/shramko-analog/n3/a.so']} if self.folder else None


def _window(monkeypatch, folder='C:/pkg/analog-v0.6.1'):
    from gui import analog, goggles
    panel = _Panel(folder)
    monkeypatch.setattr(analog, 'ACTIVE', panel)
    api = goggles.GogglesApi.__new__(goggles.GogglesApi)
    api._session = _Session()
    return api, panel


@pytest.mark.parametrize('fw', ['01.00.1000', '01.00.1300', '01.00.14.00'])
def test_the_window_button_tells_1000_and_newer_to_downgrade_and_starts_nothing(monkeypatch, fw):
    api, panel = _window(monkeypatch)
    r = api.n3_analog(True, fw)
    assert r['ok'] is False and r['downgrade'] is True and r['help'] is True
    assert 'your own step' in r['error']['text']
    assert api._session.calls == [] and panel.asked == 0


def test_the_window_button_refuses_other_firmware_without_a_downgrade_hint(monkeypatch):
    api, panel = _window(monkeypatch)
    r = api.n3_analog(True, '01.00.0400')
    assert r['ok'] is False and r['downgrade'] is False
    assert api._session.calls == [] and panel.asked == 0
    assert api.n3_analog(False, '01.00.0900')['ok'] is False and api._session.calls == []


def test_the_window_button_chains_everything_in_one_session_on_0900(monkeypatch):
    api, panel = _window(monkeypatch)
    import json
    assert api.n3_analog(True, '01.00.09.00')['ok'] is True
    [(kind, opts)] = api._session.calls
    assert kind == 'n3_analog' and opts[:3] == [sl.N3_ANALOG_FLAG, '--n3-firmware=01.00.0900',
                                                '--analog-package=C:/pkg/analog-v0.6.1']
    assert opts[3].startswith('--analog-writes=')
    assert json.loads(Path(opts[3].split('=', 1)[1]).read_text(encoding='utf-8')) == ['/data/shramko-analog/n3/a.so']
    assert sl.n3_analog_writes(opts) == ['/data/shramko-analog/n3/a.so']
    assert sl.check_argv(opts) is None


def test_the_window_button_without_the_panels_package_starts_nothing(monkeypatch):
    api, _panel = _window(monkeypatch, folder=None)
    r = api.n3_analog(True, '01.00.0900')
    assert r['ok'] is False and r['error']['code'] == 'n3_no_package' and api._session.calls == []


def test_the_panels_n3_package_comes_from_the_models_entry_and_leaves_the_panel_alone(tmp_path):
    from gui import analog
    entry = tmp_path / 'analog_cli.py'
    entry.write_text('#\n', encoding='ascii')
    asked = []

    class View:
        channel = True

        def for_goggles(self, device, incremental):
            asked.append((device, incremental))
            return {'known': True, 'others': [],
                    'main': {'version': 'v0.6.1-alpha', 'cards': ['temporary'],
                             'writes': ['/data/shramko-analog/n3/a.so', '/vendor/bin/x']}}

    class Store:
        def prepare(self, offer, view=None, **k):
            asked.append(offer['version'])
            return type('Pkg', (), {'entry': entry})()

    class Runner:
        def busy(self):
            return False

    api = analog.AnalogApi.__new__(analog.AnalogApi)
    api._runner, api._packages, api._channel = Runner(), Store(), View
    api._view, api._read, api._state = 'g3-view', {'ok': True}, 'idle'
    assert api.n3_package() == {'folder': str(tmp_path), 'writes': ['/data/shramko-analog/n3/a.so']}
    assert asked == [('e3t_zv300', '29024'), 'v0.6.1-alpha']
    assert (api._view, api._read, api._state) == ('g3-view', {'ok': True}, 'idle')


# ---- the Goggles 3 analog panel is unchanged ---------------------------------------------------------------
# sha256 (first 16 hex) of the source of every Goggles 3 panel / runner step, taken on origin/train-181 (6335de35).
# The one-button N3 only ADDS (AnalogApi.n3_package, GogglesApi.n3_analog): if any of these changes, this fails.
G3_PANEL_SOURCE = {
    'AnalogApi.start': 'da49db4cf66688fe', 'AnalogApi._act': '386cf0c5aa15dc21',
    'AnalogApi._spawn_checked': 'bf86352ef676b108', 'AnalogApi._offer_for': 'a7b5ccbffcd4eec0',
    'AnalogApi.check': 'fbb1d7672a7494a1', 'AnalogApi._adb_devices': '2086e13143ff0bea',
    'AnalogApi.stop': 'f8c04f1befdac79b', 'Runner.params': 'fb3cde825840640a', 'Runner.cli_args': '33e0cfbd2177b053',
    'Runner.start': 'b5663d475e570e1a', 'window_api': 'd02eec4141c40930', '_model_run': '7e45d807dc6c945e',
}


def test_the_goggles3_analog_panel_code_is_unchanged():
    import hashlib
    import inspect
    from gui import analog as a, analog_runner as ar
    objs = (a.AnalogApi.start, a.AnalogApi._act, a.AnalogApi._spawn_checked, a.AnalogApi._offer_for,
            a.AnalogApi.check, a.AnalogApi._adb_devices, a.AnalogApi.stop, ar.Runner.params, ar.Runner.cli_args,
            ar.Runner.start, a.window_api, a._model_run)
    got = {o.__qualname__: hashlib.sha256(inspect.getsource(o).encode()).hexdigest()[:16] for o in objs}
    assert got == G3_PANEL_SOURCE


def test_a_goggles3_try_still_gets_exactly_its_old_arguments(tmp_path):
    from gui import analog_runner as ar
    entry = tmp_path / 'analog_cli.py'
    entry.write_text('#\n', encoding='ascii')
    adb = tmp_path / 'adb.exe'
    adb.write_bytes(b'')
    p = ar.Runner.params('try', entry, adb=adb, expect_device='ABC123', expect_incremental='1600',
                         accept_risk=True, label='gl-x')
    assert 'model' not in p
    assert ar.Runner.cli_args(None, 'try', p, tmp_path / 'run') == [
        'try', '--json', '--adb', str(adb), '--out', str(tmp_path / 'run'), '--expect-device', 'ABC123',
        '--expect-incremental', '1600', '--label', 'gl-x', '--no-service-mode', '--accept-risk']


# ---- item 4: zv300 stays refused until an owner confirms the picture -------------------------------------
def test_the_n3_profile_stays_refused_until_hardware_confirms():
    assert device_profiles.lookup('zv300').path == 'refused'


# ---- review F1: a window close / log-off / shutdown mid-analog runs the rollback through the dead man ---------
def _console_session(monkeypatch, tmp_path, on_wait):
    """n3_analog_mode with fakes for every goggles step; on_wait(calls) runs where the session waits for Stop."""
    pkg = tmp_path / 'pkg'
    pkg.mkdir()
    (pkg / 'analog_cli.py').write_text('# fake\n', encoding='ascii')
    adb = tmp_path / 'adb.exe'
    adb.write_bytes(b'')
    import deploy_goggles3
    monkeypatch.setattr(deploy_goggles3, 'find_adb', lambda **k: str(adb))
    chain = Chain()
    rec = chain.calls.append
    monkeypatch.setattr(n3_adb, 'run', lambda **k: rec('activate') or 0)
    monkeypatch.setattr(n3_adb, 'one_shot', chain.shot)
    monkeypatch.setattr(n3_adb, 'stop_and_revert', lambda **k: rec('close') or 0)
    monkeypatch.setattr(sl, 'n3_analog_kept', lambda shot: [])

    class _Out:
        stdout = 'connected to 192.168.60.2:5555'
    monkeypatch.setattr(sl.subprocess, 'run', lambda args, **k: rec(' '.join(args[1:])) or _Out())
    monkeypatch.setattr(sl, '_n3_analog_verb', lambda adb, package, verb, serial, inc, writes=(), timeout=None:
                        rec('%s %s' % (verb, timeout)) or 0)
    monkeypatch.setattr(n3_onebutton, '_wait_for_stop', lambda: on_wait(chain.calls))
    code = sl.n3_analog_mode([sl.N3_ANALOG_FLAG, '--n3-firmware=01.00.0900', '--analog-package=%s' % pkg])
    return code, chain.calls


EMERGENCY = ['end 1.25', 'shot:stop adbd; setprop service.adb.root 0; setprop service.adb.tcp.port -1', 'close']


def test_a_window_close_while_analog_runs_ends_it_puts_adb_back_and_closes_the_channel(monkeypatch, tmp_path,
                                                                                       dead_man):
    seen = {}

    def window_closed(calls):
        assert len(dead_man) == 1 and dead_man[0]['active']() is True
        seen['before'] = len(calls)
        dead_man[0]['request_stop'](None, timeout=2.5)        # what the dead man sends on the close event
    code, calls = _console_session(monkeypatch, tmp_path, window_closed)
    assert code == 0
    assert calls[seen['before'] - 1] == 'try None'
    assert calls[seen['before']:] == EMERGENCY                 # end bounded to half the budget, then adb, then nc
    assert calls.count('close') == 1 and calls.count('end 1.25') == 1 and not any(
        c.startswith('end None') for c in calls)                  # run()'s finally did not undo a second time
    assert dead_man[0]['active']() is False                     # cleared once the session is over
    assert dead_man[0]['keep_alive'](None) is None


def test_a_normal_stop_rolls_back_once_and_leaves_the_dead_man_inactive(monkeypatch, tmp_path, dead_man):
    def stopped(_calls):
        raise KeyboardInterrupt
    code, calls = _console_session(monkeypatch, tmp_path, stopped)
    assert code == 0 and calls[-4:] == ['end None', 'disconnect 192.168.60.2:5555', EMERGENCY[1], 'close']
    assert dead_man[0]['active']() is False
    assert dead_man[0]['request_stop'](None, timeout=2.5) is False and calls.count('close') == 1


def test_a_refused_start_installs_no_dead_man(monkeypatch, tmp_path, dead_man):
    assert sl.n3_analog_mode([sl.N3_ANALOG_FLAG, '--n3-firmware=01.00.1300',
                              '--analog-package=%s' % tmp_path]) == 1
    assert dead_man == []


def test_the_emergency_stop_runs_every_step_once_even_when_the_end_times_out():
    import subprocess
    calls = []
    state = n3_onebutton.new_state()
    kw = dict(log=lambda _t: None, shot=lambda cmd: calls.append('shot:' + cmd),
              close_channel=lambda: calls.append('close'))

    def slow_end(serial, inc, limit):
        calls.append('end %s %s %s' % (serial, inc, limit))
        raise subprocess.TimeoutExpired('end', limit)
    assert n3_onebutton.emergency_stop(state, 2.5, analog_end=slow_end, **kw) is False   # nothing started yet
    assert calls == []
    state.update(started=True, tried=True, saved={'service.adb.root': '1', 'service.adb.tcp.port': '5555',
                                                    'init.svc.adbd': 'running'})
    assert n3_onebutton.emergency_stop(state, 2.5, analog_end=slow_end, **kw) is True
    assert calls == ['end 192.168.60.2:5555 29024 1.25', 'shot:stop adbd; setprop service.adb.root 1; '
                     'setprop service.adb.tcp.port 5555; start adbd', 'close']
    assert n3_onebutton.emergency_stop(state, 2.5, analog_end=slow_end, **kw) is False and len(calls) == 3


# ---- review F2: an activation that fails after the listener start closes that listener again -----------------
STOP_PKT = bytes(duml.n3_cmd_pkt(duml.N3_STOP_CMD))


class _Link:
    def __init__(self):
        self.written, self.closed = [], False

    def read(self, size, timeout_ms=None):
        return b''

    def write(self, pkt, timeout_ms=None):
        self.written.append(bytes(pkt))

    def close(self):
        self.closed = True


def _activate(monkeypatch, host='SET', answers=True, who='uid=0(root) gid=0(root)'):
    monkeypatch.setattr(n3_adb, 'spawn_shell', lambda link, **k: None)
    monkeypatch.setattr(n3_adb, 'ensure_host_ip', lambda log=None: host)
    monkeypatch.setattr(n3_adb, 'wait_for_shell', lambda **k: answers)
    link = _Link()
    code = n3_adb.activate(link, log=lambda _t: None, one_shot=lambda c: who, sleeper=lambda _s: None)
    return code, link


@pytest.mark.parametrize('host,answers,who', [('INACTIVE', True, 'uid=0'), ('NOTFOUND', True, 'uid=0'),
                                              ('ERROR', True, 'uid=0'), ('SET', False, 'uid=0'), ('SET', True, '')])
def test_an_activation_that_fails_after_the_listener_start_closes_the_listener(monkeypatch, host, answers, who):
    code, link = _activate(monkeypatch, host, answers, who)
    assert code == 1 and link.written == [STOP_PKT] and link.closed


def test_an_error_after_the_listener_start_sends_the_stop_before_it_propagates(monkeypatch):
    link = _Link()
    monkeypatch.setattr(n3_adb, 'spawn_shell', lambda link, **k: None)
    monkeypatch.setattr(n3_adb, 'ensure_host_ip', lambda log=None: (_ for _ in ()).throw(RuntimeError('netsh')))
    with pytest.raises(RuntimeError):
        n3_adb.activate(link, log=lambda _t: None, one_shot=lambda c: 'uid=0', sleeper=lambda _s: None)
    assert link.written == [STOP_PKT] and link.closed


def test_a_working_activation_keeps_its_listener(monkeypatch):
    code, link = _activate(monkeypatch)
    assert code == 0 and link.written == [] and link.closed
