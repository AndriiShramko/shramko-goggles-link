"""Fakes for the backend tests: no USB, no adb, no goggles, no upstream import."""
import io
import json
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import gl_events  # noqa: E402
import gl_session  # noqa: E402


class NotConnected(RuntimeError):
    pass


class UsbBusy(RuntimeError):
    pass


class NotGoggles3(RuntimeError):
    pass


class TwoGoggles(RuntimeError):
    pass


class GogglesLost(RuntimeError):
    pass


class StreamError(RuntimeError):
    pass


class SelinuxWriteMismatch(Exception):
    pass


class UninstallFailed(SystemExit):
    pass


class FakeGoggles:
    def __init__(self, adb_mode=False, enable_ok=True, firmware='01.00.1400'):
        self.adb_mode = adb_mode
        self.enable_ok = enable_ok
        self.firmware = firmware
        self.enabled = 0

    def detect(self):
        return dict(model='DJI Goggles 3', device_id='zv902', firmware=self.firmware)

    def enable(self, log=print):
        self.enabled += 1
        return self.enable_ok


class FakeAdb:
    def __init__(self, online_after=0, present=True):
        self.online_after = online_after      # online() turns True after this many calls
        self.present = present
        self.online_calls = 0

    def online(self):
        self.online_calls += 1
        return self.online_calls > self.online_after

    def find_goggles(self):
        return self.present


class Recorder:
    """Collects the events an Emitter writes, parsed back from JSON."""

    def __init__(self):
        self.buffer = io.StringIO()
        self.emitter = gl_events.Emitter(self.buffer)

    @property
    def events(self):
        return [json.loads(line) for line in self.buffer.getvalue().splitlines()]

    def of(self, kind):
        return [e for e in self.events if e['event'] == kind]

    def states(self):
        return [e['state'] for e in self.of('state')]

    def errors(self):
        return [e['code'] for e in self.of('error')]


def make_deps(open_results=(), run_results=(), deploy_results=(), session=None, uninstall_result=None):
    """Deps whose upstream calls replay the given scripts.

    Each *_results item is a value to return or an exception to raise, consumed in order; the last
    one repeats. `calls` on the returned object lists what was called."""
    calls = []
    slept = []

    def replay(name, script):
        state = {'i': 0}

        def step(*_a, **_k):
            calls.append(name)
            item = script[min(state['i'], len(script) - 1)] if script else None
            state['i'] += 1
            if isinstance(item, BaseException) or (isinstance(item, type) and issubclass(item, BaseException)):
                raise item
            return item
        return step

    session = session if session is not None else {}

    def stop_receiver(adb, log=print, warn=None):
        calls.append('stop_receiver')
        log('      bridge stopped')            # the real one logs every step
        session['receiver_started'] = False
        session['selinux_wrote'] = False

    def parse_args(argv):
        calls.append('parse_args')
        if '--bogus' in argv:
            raise SystemExit(2)
        return SimpleNamespace(argv=list(argv))

    goggles_usb = SimpleNamespace(NotConnected=NotConnected, UsbBusy=UsbBusy, NotGoggles3=NotGoggles3,
                                  Goggles=SimpleNamespace(open=replay('open', list(open_results))))
    deploy = SimpleNamespace(SESSION=session, SelinuxWriteMismatch=SelinuxWriteMismatch,
                             UninstallFailed=UninstallFailed,
                             deploy=replay('deploy', list(deploy_results)),
                             uninstall=replay('uninstall', [uninstall_result]),
                             stop_receiver=stop_receiver, read_health=lambda adb: None)
    eyepiece_pc = SimpleNamespace(GogglesLost=GogglesLost, StreamError=StreamError, parse_args=parse_args,
                                  run=replay('run', list(run_results)))
    deadman = SimpleNamespace(progress=lambda: None, marking=lambda log: log)
    deps = gl_session.Deps(goggles_usb=goggles_usb, deploy=deploy, eyepiece_pc=eyepiece_pc, deadman=deadman,
                           device_profiles=SimpleNamespace(TwoGoggles=TwoGoggles), sleep=slept.append,
                           shield=lambda: calls.append('shield'))
    return deps, calls, slept
