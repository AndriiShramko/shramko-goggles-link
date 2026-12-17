"""macOS launcher: Stop reaches the goggles also when their adb transport id changed during the stream (a replugged cable,
a restarted adb server), and never another device. The Mac app's Stop (mac-app/backend) uses the same
service_mode.tie_before_stop. deploy_goggles3.Adb's own code runs here over a faked adb program: no adb, no goggles."""
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'mac'))
import deadman  # noqa: E402
import goggles_link_mac as launcher  # noqa: E402

GOGGLES, PHONE = ('987654321ABCDEF', '2', 'e3t_zv902'), ('phone', '1', 'oriole')      # serial, transport id, product
REPLUGGED = (GOGGLES[0], '4', GOGGLES[2])                                           # the same goggles, a new id
SWAPPED = [(PHONE[0], '2', PHONE[2]), (GOGGLES[0], '1', GOGGLES[2])]                # adb restarted: ids start at 1


class AdbProgram:
    """What `adb` does with a list of devices; landed: (product, command) of every command that reached one."""

    def __init__(self, *devices):
        self.there, self.landed, self.asked = list(devices), [], 0
        self.adb = launcher.deploy.Adb('adb')
        self.adb._run = self._run

    def _run(self, args, timeout=60, targeted=True):
        args = (self.adb._target() if targeted else []) + list(args)
        if args[0] == 'devices':
            self.asked += 1
            return self._answer(args, 'List of devices attached\n' + ''.join(
                '%s device usb:1-1 transport_id:%s\n' % d[:2] for d in self.there))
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
    def _answer(args, out='', err=''):
        return launcher.deploy.subprocess.CompletedProcess(args, 1 if err else 0, out, err)


def run(monkeypatch, program, argv=(), during_the_stream=lambda: None):
    """main() with the goggles in service mode; every Stop is one 'stop' command in program.landed."""
    session = {}
    monkeypatch.setattr(sys, 'argv', ['shramko-goggles-link', *argv])
    monkeypatch.setattr(launcher.deploy, 'find_adb', lambda path=None: 'adb')
    monkeypatch.setattr(launcher.deploy, 'Adb', lambda exe: program.adb)
    monkeypatch.setattr(launcher.deploy, 'SESSION', session)
    monkeypatch.setattr(launcher.deploy, 'deploy', lambda adb, log=None: session.update(receiver_started=True))
    monkeypatch.setattr(launcher.deploy, 'stop_receiver', lambda adb, **k: adb.shell('stop') and 'left' or 'finished')
    # never the real guard of this PC: a copy of the program may run there
    monkeypatch.setattr(launcher.instance_guard, 'acquire',
                        lambda name=None, log=None: SimpleNamespace(release=lambda: None))
    monkeypatch.setattr(launcher, 'wait_for_goggles', lambda: SimpleNamespace(adb_mode=True, driver='libusb-1.0'))
    monkeypatch.setattr(launcher, 'already_deployed', lambda adb: False)
    monkeypatch.setattr(launcher.tinkerglass_guard, 'present', lambda *a, **k: False)
    monkeypatch.setattr(launcher.signal, 'signal', lambda *a: None)
    monkeypatch.setattr(deadman, 'install', lambda *a, **k: None)
    monkeypatch.setattr(deadman, 'run_stream', lambda *a, **k: during_the_stream())
    monkeypatch.delenv('SHRAMKO_GOGGLES', raising=False)
    launcher.main()


@pytest.mark.parametrize('after', [[REPLUGGED], [PHONE, REPLUGGED], SWAPPED],
                         ids=['cable_replugged', 'cable_replugged_and_a_phone', 'adb_server_restarted'])
def test_stop_reaches_goggles_that_got_another_number(monkeypatch, after):
    program = AdbProgram(GOGGLES)
    run(monkeypatch, program, during_the_stream=lambda: program.there.__setitem__(slice(None), after))
    assert program.landed == [('e3t_zv902', 'stop')]


@pytest.mark.parametrize('after', [[PHONE], [], [REPLUGGED, ('another_one', '5', GOGGLES[2])]],
                         ids=['only_a_phone', 'nothing', 'two_goggles'])
def test_stop_without_these_goggles_sends_nothing_to_another_device(monkeypatch, after):
    program = AdbProgram(GOGGLES)
    run(monkeypatch, program, during_the_stream=lambda: program.there.__setitem__(slice(None), after))
    assert program.landed == []


def test_the_usual_stop_does_not_look_for_goggles_that_answer(monkeypatch):
    program, asked = AdbProgram(PHONE, GOGGLES), []
    run(monkeypatch, program, during_the_stream=lambda: asked.append(program.asked))
    assert program.landed == [('e3t_zv902', 'stop')] and [program.asked] == asked


def test_stop_receiver_with_a_phone_on_the_same_mac(monkeypatch):
    program = AdbProgram(PHONE, GOGGLES)
    run(monkeypatch, program, ['--stop-receiver'])
    assert program.landed == [('e3t_zv902', 'stop')]


def test_a_second_ctrl_c_before_the_stop_does_not_skip_it(monkeypatch):
    program = AdbProgram(GOGGLES)

    def ctrl_c(*a, **k):
        raise KeyboardInterrupt
    run(monkeypatch, program, during_the_stream=lambda: monkeypatch.setattr(program.adb, 'product_of', ctrl_c))
    assert program.landed == [('e3t_zv902', 'stop')]
