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

N3_USB = [('Goggles_N3 -XXXX', 'zv300')]
ASSISTANT = [(7, 'DJI Assistant 2.exe', r'C:\Program Files\DJI Product\DJI Assistant 2\DJI Assistant 2.exe')]


class _Link:
    def close(self):
        pass


# ---- item 1: DJI Assistant 2 before the N3 activation -----------------------------------------------
def _assistant_running(monkeypatch):
    import winpnp
    monkeypatch.setattr(n3_adb.sys, 'platform', 'win32')
    monkeypatch.setattr(winpnp, 'dji_assistant_processes', lambda: list(ASSISTANT))
    monkeypatch.setattr(winpnp, 'program_names', lambda procs: [p[1] for p in procs])


@pytest.mark.parametrize('entry', ['run', 'run_sweep'])
def test_the_n3_activation_opens_no_usb_while_dji_assistant_runs(monkeypatch, entry):
    _assistant_running(monkeypatch)
    opened, said = [], []
    monkeypatch.setattr(n3_adb, 'open_link', lambda log: opened.append(1) or _Link())
    monkeypatch.setattr(n3_adb, 'activate', lambda link, log=None: 0)
    monkeypatch.setattr(n3_adb, 'sweep_payloads', lambda link, log=None: 0)
    assert getattr(n3_adb, entry)(log=said.append, usb=N3_USB, firmware='01.00.0900') == 1
    assert not opened
    assert 'DJI Assistant 2.exe' in '\n'.join(said) and 'd6' in '\n'.join(said)


def test_the_console_n3_modes_recheck_assistant_with_the_goggles3_gate(monkeypatch):
    # The Goggles 3 path re-checks Assistant at the top of every round (assistant_gate, no question); the N3
    # modes now pass that same gate into n3_adb, which runs it right before the libusb open.
    _assistant_running(monkeypatch)
    opened = []
    monkeypatch.setattr(n3_adb, 'refuse_usb', lambda usb=None: None)
    monkeypatch.setattr(n3_adb, 'open_link', lambda log: opened.append(1) or _Link())
    monkeypatch.setattr(n3_adb, 'activate', lambda link, log=None: 0)
    with pytest.raises(sl.AssistantOpen):
        sl.n3_adb_mode([sl.N3_ADB_FLAG, '--n3-firmware=01.00.0900'])
    assert not opened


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
                    close_channel=lambda: rec('close'))


def test_one_start_runs_root_then_the_analog_try_then_the_full_rollback():
    c = Chain()
    assert n3_onebutton.run('01.00.0900', **c.kwargs()) == 0
    assert c.calls == ['activate 01.00.0900', 'kept', 'shot:' + n3_onebutton.ADB_TCP_ON,
                       'connect 192.168.60.2:5555', 'try 192.168.60.2:5555 29024', 'end 192.168.60.2:5555 29024',
                       'disconnect 192.168.60.2:5555',
                       'shot:stop adbd; setprop service.adb.root 0; setprop service.adb.tcp.port -1', 'close']
    assert not any('sys.usb.config' in cmd or 'persist.' in cmd for cmd in c.cmds)     # no composition change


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
    assert seen['assistant'] is sl.assistant_gate and seen['firmware'] == '01.00.0900'
    ran = []

    class _Done:
        returncode = 0
    monkeypatch.setattr(sl.subprocess, 'run', lambda args, **k: ran.append(args) or _Done())
    got['analog_try'](n3_onebutton.SERIAL, '29024')
    args = ran[0]
    assert args[:3] == ['prog', ar.HIDDEN_FLAG, str(pkg)] and args[3] == 'try'
    for want in (['--expect-device', '192.168.60.2:5555'], ['--expect-incremental', '29024'], ['--adb', str(adb)]):
        assert args[args.index(want[0]) + 1] == want[1]
    assert '--no-service-mode' in args and '--accept-risk' in args


# ---- item 4: zv300 stays refused until an owner confirms the picture -------------------------------------
def test_the_n3_profile_stays_refused_until_hardware_confirms():
    assert device_profiles.lookup('zv300').path == 'refused'
