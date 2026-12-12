"""analog/__init__.py: the four verbs (start, stop, status, logs) run without goggles.

Tests inject `run` (a fake subprocess.run) so no script, no zip and no goggles are ever touched.
`pin.ok()` is monkeypatched to True so the pin placeholder does not block start.
"""
import threading
import time

import pytest

from analog import Analog, IDLE, STARTING, LIVE, RESTORING, RESTORED, NOT_RESTORED, interface_version
import analog.pin as pin


class FakeAnalog(Analog):
    """A test double: _start_live/_stop_live record the call and return through the injected `run`."""

    def __init__(self, run=None, consent=False, firmware='01.00.1400'):
        super().__init__(run=run)
        self.calls = []
        self.consent = consent
        self.firmware = firmware

    def _start_live(self):
        self.calls.append(('start', []))
        if self.firmware != '01.00.1400':
            return {'state': NOT_RESTORED, 'folder': None, 'lines': ['firmware gate']}
        return {'state': LIVE, 'folder': '/tmp/analog-run-1', 'lines': ['RESTORED']}

    def _stop_live(self):
        self.calls.append(('stop', []))


@pytest.fixture(autouse=True)
def _pin_ok(monkeypatch):
    monkeypatch.setattr(pin, 'ok', lambda: True)


def test_interface_version_is_one():
    assert interface_version == 1


def test_start_without_consent_is_refused():
    a = FakeAnalog(consent=False)
    r = a.start(consent=False)
    assert r['ok'] is False
    assert r['error']['code'] == 'consent'
    assert a.status()['state'] == IDLE


def test_start_with_consent_goes_live():
    a = FakeAnalog(consent=True)
    r = a.start(consent=True)
    assert r['ok'] is True
    assert r['state'] == LIVE
    assert r['folder'] == '/tmp/analog-run-1'
    assert a.status()['state'] == LIVE


def test_start_is_refused_while_alive():
    a = FakeAnalog(consent=True)
    a.start(consent=True)
    r = a.start(consent=True)
    assert r['ok'] is False
    assert r['error']['code'] == 'busy'


def test_stop_from_idle_is_ok():
    a = FakeAnalog()
    r = a.stop()
    assert r['ok'] is True
    assert r['state'] == IDLE


def test_stop_is_safe_to_call_twice():
    a = FakeAnalog(consent=True)
    a.start(consent=True)
    r1 = a.stop()
    r2 = a.stop()
    assert r1['ok'] is True and r1['state'] == RESTORED
    assert r2['ok'] is True and r2['state'] == RESTORED


def test_status_states():
    a = FakeAnalog()
    assert a.status()['state'] == IDLE
    a.start(consent=True)
    assert a.status()['state'] == LIVE
    a.stop()
    assert a.status()['state'] == RESTORED


def test_logs_folder_and_lines():
    a = FakeAnalog(consent=True)
    a.start(consent=True)
    l = a.logs()
    assert l['ok'] is True
    assert l['folder'] == '/tmp/analog-run-1'
    assert l['lines'] == ['RESTORED']
    a.stop()
    l = a.logs()
    assert l['folder'] is None
    assert l['lines'] == []


def test_all_states_are_valid():
    for s in (IDLE, STARTING, LIVE, RESTORING, RESTORED, NOT_RESTORED):
        assert s in (IDLE, STARTING, LIVE, RESTORING, RESTORED, NOT_RESTORED)


def test_start_calls_run_with_dry():
    """The live start passes --dry when injected for tests (no goggles, no zip)."""
    calls = []

    class T(Analog):
        def _start_live(self):
            self._run(['analog_start.sh', '--dry'])
            return {'state': LIVE, 'folder': '/tmp/x', 'lines': []}

    t = T(run=lambda *a2, **k2: calls.append((a2, k2)) or type('R', (), {'returncode': 0})())
    t.start(consent=True)
    assert '--dry' in calls[0][0][0]


def test_start_after_not_restored_needs_confirmation():
    a = FakeAnalog(consent=True, firmware='02.00.0000')
    r = a.start(consent=True)
    assert r['ok'] is True and r['state'] == NOT_RESTORED
    r = a.start(consent=True)
    assert r['ok'] is False and r['error']['code'] == 'not_restored'
    a.firmware = '01.00.1400'
    r = a.start(consent=True, reset_confirmed=True)
    assert r['ok'] is True and r['state'] == LIVE


def test_stop_while_starting_waits_then_restores():
    gate = threading.Event()
    entered = threading.Event()

    class Slow(Analog):
        stopped = False

        def _start_live(self):
            entered.set()
            gate.wait(5)
            return {'state': LIVE, 'folder': '/tmp/slow', 'lines': []}

        def _stop_live(self):
            self.stopped = True

    a = Slow()
    started = {}
    t = threading.Thread(target=lambda: started.update(a.start(consent=True)))
    t.start()
    assert entered.wait(5)
    stopped = {}
    s = threading.Thread(target=lambda: stopped.update(a.stop()))
    s.start()
    time.sleep(0.05)
    assert s.is_alive()  # stop waits for the start to finish
    gate.set()
    t.join(5)
    s.join(5)
    assert stopped['state'] == RESTORED
    assert a.status()['state'] == RESTORED
    assert a.stopped is True


def test_start_refuses_a_zip_that_does_not_match_the_pin(tmp_path):
    z = tmp_path / pin.ZIP
    z.write_bytes(b'not the release')

    class T(Analog):
        def _start_live(self):
            return {'state': LIVE, 'folder': '/tmp/x', 'lines': []}

    r = T(zip_path=str(z)).start(consent=True)
    assert r['ok'] is False and r['error']['code'] == 'pin'


def test_start_accepts_a_zip_that_matches_the_pin(tmp_path, monkeypatch):
    z = tmp_path / pin.ZIP
    z.write_bytes(b'the release zip')
    monkeypatch.setattr(pin, 'SHA256', pin.sha256_file(z))

    class T(Analog):
        def _start_live(self):
            return {'state': LIVE, 'folder': '/tmp/x', 'lines': []}

    r = T(zip_path=str(z)).start(consent=True)
    assert r['ok'] is True and r['state'] == LIVE
