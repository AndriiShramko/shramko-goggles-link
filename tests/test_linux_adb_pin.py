"""Linux launcher: adb is pinned to the goggles before the first command of a session.

Goggles that were in service mode already (a second start in one power cycle) went to deploy without adb being asked
for them, so Adb.serial/transport stayed empty and each later command named no device: with a phone with USB debugging
on the same PC adb refuses ("more than one device"), and with the goggles gone the phone alone gets the command. The
macOS launcher had the same fault (add7365). deploy_goggles3.Adb's own code runs here over a faked adb program."""
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import deploy_goggles3 as deploy

LAUNCHER = Path(__file__).resolve().parents[1] / 'linux' / 'goggles_link_linux.py'
GOGGLES, PHONE = ('987654321ABCDEF', '2', 'e3t_zv902'), ('phone', '1', 'oriole')      # serial, transport id, product


class AdbProgram:
    """What `adb` does with a list of devices. listed_after: `adb devices` leaves the goggles out that many times.
    landed: (product, command) of every command that reached a device."""

    def __init__(self, *devices, listed_after=0):
        self.there, self.listed_after, self.asked, self.landed = list(devices), listed_after, 0, []
        self.adb = deploy.Adb('adb')
        self.adb._run = self._run

    def _run(self, args, timeout=60, targeted=True):
        args = (self.adb._target() if targeted else []) + list(args)
        if args[0] == 'devices':
            self.asked += 1
            rows = [d for d in self.there if d is not GOGGLES or self.asked > self.listed_after]
            return self._answer(args, ''.join('%s device usb:1-1 transport_id:%s\n' % d[:2] for d in rows), head=True)
        found = self.there
        if args[0] in ('-t', '-s'):
            found = [d for d in found if d[args[0] == '-t'] == args[1]]
            args = args[2:]
        if len(found) != 1:
            return self._answer(args, err='adb: more than one device/emulator' if found else 'adb: device not found')
        if args[-1] == 'getprop ro.product.device':
            return self._answer(args, found[0][2] + '\n')
        self.landed.append((found[0][2], args[-1]))
        return self._answer(args)

    @staticmethod
    def _answer(args, out='', err='', head=False):
        return deploy.subprocess.CompletedProcess(args, 1 if err else 0, head * 'List of devices attached\n' + out, err)


class Goggles:
    """The opened goggles on USB; sent: what the launcher sent them."""
    driver = 'libusb-1.0'

    def __init__(self, adb_mode, on_enable=None):
        self.adb_mode, self.on_enable, self.sent = adb_mode, on_enable, []

    def detect(self):
        self.sent.append('detect')
        return {'model': 'DJI Goggles 3', 'firmware': '01.00.1600'}

    def enable(self, log=print):
        self.sent.append('enable')
        if self.on_enable:
            self.on_enable()
        return True


@pytest.fixture
def launcher(monkeypatch):
    """The launcher as a module, with no USB and a clock that only counts (module.slept)."""
    spec = importlib.util.spec_from_file_location('goggles_link_linux_pin_test', LAUNCHER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.slept, module.said = [], []
    monkeypatch.setattr(module, 'time', SimpleNamespace(sleep=module.slept.append, monotonic=lambda: 0.0))
    monkeypatch.setattr(module, 'say', module.said.append)
    monkeypatch.setattr(module.tinkerglass_guard, 'present', lambda *a, **k: False)
    monkeypatch.delenv('SHRAMKO_GOGGLES', raising=False)
    return module


def _start(launcher, program, goggles):
    launcher.wait_for_goggles = lambda: goggles
    launcher.reach_service_mode(program.adb)
    return program.adb


def test_goggles_in_service_mode_and_a_phone_on_the_same_pc(launcher):
    program, goggles = AdbProgram(PHONE, GOGGLES), Goggles(adb_mode=True)
    adb = _start(launcher, program, goggles)
    assert adb._target() == ['-t', '2'] and launcher.said[-1] == 'Already in service mode.'
    assert adb.shell('touch /data/local/tmp/fb_stop') == ''
    assert program.landed == [('e3t_zv902', 'touch /data/local/tmp/fb_stop')]
    assert goggles.sent == [] and launcher.slept == []


def test_a_phone_that_appears_during_the_session(launcher):
    program = AdbProgram(GOGGLES)
    adb = _start(launcher, program, Goggles(adb_mode=True))
    program.there.append(PHONE)
    assert adb.shell('touch /data/local/tmp/fb_stop') == ''                  # Stop still reaches the goggles
    assert program.landed == [('e3t_zv902', 'touch /data/local/tmp/fb_stop')]
    program.there.remove(GOGGLES)
    assert 'not found' in adb.shell('touch /data/local/tmp/fb_stop')         # the goggles gone: never the phone instead
    assert [product for product, _cmd in program.landed] == ['e3t_zv902']


def test_goggles_in_service_mode_that_adb_does_not_list_yet(launcher):
    """The phone is there all the time: it is neither taken for the goggles nor does it end the wait."""
    program, goggles = AdbProgram(PHONE, GOGGLES, listed_after=3), Goggles(adb_mode=True)
    adb = _start(launcher, program, goggles)
    assert adb._target() == ['-t', '2'] and launcher.said[-1] == 'adb sees the goggles.'
    assert launcher.slept == [1, 1, 1] and goggles.sent == [] and program.landed == []


def test_goggles_in_service_mode_that_adb_never_lists(launcher):
    program, goggles = AdbProgram(PHONE), Goggles(adb_mode=True)
    with pytest.raises(SystemExit) as e:
        _start(launcher, program, goggles)
    assert 'adb never saw the goggles' in str(e.value) and len(launcher.slept) == 60
    assert goggles.sent == [] and program.landed == []


@pytest.mark.parametrize('argv', [[], ['--redeploy']], ids=['listed_late', 'redeploy'])
def test_the_whole_run_sends_nothing_before_the_pin(launcher, monkeypatch, argv):
    """main(): setup and Stop get an adb that names the goggles, also when the question whether the receiver still runs
    (already_deployed, the only other place that asks adb for them) was skipped or came before adb listed them."""
    import deadman
    program, pins = AdbProgram(PHONE, GOGGLES, listed_after=0 if argv else 1), []

    def fake_deploy(adb, log=None):
        pins.append(adb._target())
        launcher.deploy.SESSION['receiver_started'] = True

    launcher.wait_for_goggles = lambda: Goggles(adb_mode=True)
    monkeypatch.setattr(launcher, 'stream_args_or_exit', lambda argv: None)
    monkeypatch.setattr(launcher.deploy, 'find_adb', lambda explicit=None: 'adb')
    monkeypatch.setattr(launcher.deploy, 'Adb', lambda exe: program.adb)
    monkeypatch.setattr(launcher.deploy, 'SESSION', {})
    monkeypatch.setattr(launcher.deploy, 'deploy', fake_deploy)
    monkeypatch.setattr(launcher.deploy, 'stop_receiver', lambda adb, **k: pins.append(adb._target()))
    monkeypatch.setattr(launcher.signal, 'signal', lambda *a: None)
    monkeypatch.setattr(deadman, 'install', lambda *a, **k: None)
    monkeypatch.setattr(deadman, 'run_stream', lambda *a, **k: None)
    monkeypatch.setattr(sys, 'argv', [str(LAUNCHER), *argv])
    launcher.main()
    assert pins == [['-t', '2'], ['-t', '2']] and program.landed == []


# -- Stop (adversary review): an adb that is tied to the goggles must still reach them when their number changed ------
REPLUGGED = (GOGGLES[0], '4', GOGGLES[2])                                           # the same goggles, a new transport id
SWAPPED = [(PHONE[0], '2', PHONE[2]), (GOGGLES[0], '1', GOGGLES[2])]                # adb server restarted: ids start at 1


def _main(launcher, monkeypatch, program, argv, during_the_stream=lambda: None):
    """main() with the goggles in service mode; every Stop is one 'stop' command in program.landed."""
    import deadman
    launcher.wait_for_goggles = lambda: Goggles(adb_mode=True)
    monkeypatch.setattr(launcher, 'stream_args_or_exit', lambda argv: None)
    monkeypatch.setattr(launcher.deploy, 'find_adb', lambda explicit=None: 'adb')
    monkeypatch.setattr(launcher.deploy, 'Adb', lambda exe: program.adb)
    monkeypatch.setattr(launcher.deploy, 'SESSION', {})
    monkeypatch.setattr(launcher.deploy, 'deploy',
                        lambda adb, log=None: launcher.deploy.SESSION.update(receiver_started=True))
    monkeypatch.setattr(launcher.deploy, 'stop_receiver', lambda adb, **k: adb.shell('stop') and 'left' or 'finished')
    monkeypatch.setattr(launcher.signal, 'signal', lambda *a: None)
    monkeypatch.setattr(deadman, 'install', lambda *a, **k: None)
    monkeypatch.setattr(deadman, 'run_stream', lambda *a, **k: during_the_stream())
    monkeypatch.setattr(sys, 'argv', [str(LAUNCHER), *argv])
    launcher.main()


@pytest.mark.parametrize('after', [[REPLUGGED], [PHONE, REPLUGGED], SWAPPED],
                         ids=['cable_replugged', 'cable_replugged_and_a_phone', 'adb_server_restarted'])
def test_stop_reaches_goggles_that_got_another_number(launcher, monkeypatch, after):
    program = AdbProgram(GOGGLES)
    _main(launcher, monkeypatch, program, ['--redeploy'], lambda: program.there.__setitem__(slice(None), after))
    assert program.landed == [('e3t_zv902', 'stop')]


@pytest.mark.parametrize('after', [[PHONE], [], [REPLUGGED, ('another_one', '5', GOGGLES[2])]],
                         ids=['only_a_phone', 'nothing', 'two_goggles'])
def test_stop_without_these_goggles_sends_nothing_to_another_device(launcher, monkeypatch, after):
    program = AdbProgram(GOGGLES)
    _main(launcher, monkeypatch, program, ['--redeploy'], lambda: program.there.__setitem__(slice(None), after))
    assert program.landed == []


def test_stop_does_not_look_for_goggles_that_answer(launcher, monkeypatch):
    """The usual Stop: no `adb devices` and no question to the phone before it."""
    program = AdbProgram(PHONE, GOGGLES)
    asked = []
    _main(launcher, monkeypatch, program, ['--redeploy'], lambda: asked.append(program.asked))
    assert program.landed == [('e3t_zv902', 'stop')] and program.asked == asked[0]


def test_stop_receiver_with_a_phone_on_the_same_pc(launcher, monkeypatch):
    program = AdbProgram(PHONE, GOGGLES)
    _main(launcher, monkeypatch, program, ['--stop-receiver'])
    assert program.landed == [('e3t_zv902', 'stop')]


def test_another_model_in_service_mode_is_named(launcher):
    """An Integra or Goggles 2: the person reads what adb lists, not only that the goggles were never seen."""
    program = AdbProgram(('987654321ABCDEF', '1', 'another_dji'))
    with pytest.raises(SystemExit) as e:
        _start(launcher, program, Goggles(adb_mode=True))
    assert 'adb never saw the goggles (it lists: another_dji)' in str(e.value) and '987654321' not in str(e.value)
    assert program.landed == []


# -- the normal path, as before the change (passes on the old code too) --------------------------------------------
def test_stock_goggles_are_switched_to_service_mode_as_before(launcher):
    program = AdbProgram(PHONE)
    goggles = Goggles(adb_mode=False, on_enable=lambda: program.there.append(GOGGLES))
    adb = _start(launcher, program, goggles)
    assert goggles.sent == ['detect', 'enable'] and launcher.slept == [1] and adb._target() == ['-t', '2']
    assert launcher.said == ['Goggles found (libusb-1.0).', 'Model: DJI Goggles 3, firmware: 01.00.1600',
                             'Enabling temporary service mode (undone by rebooting the goggles)...',
                             'Waiting for adb...', 'adb sees the goggles.']


def test_goggles_that_refuse_service_mode_end_the_run_as_before(launcher):
    goggles = Goggles(adb_mode=False)
    goggles.enable = lambda log=print: False
    with pytest.raises(SystemExit) as e:
        _start(launcher, AdbProgram(), goggles)
    assert str(e.value) == 'The goggles did not switch to service mode.' and launcher.slept == []
