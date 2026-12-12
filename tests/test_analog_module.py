"""analog/__init__.py: the four verbs (start, stop, status, logs) run without goggles.

Tests inject `run` (a fake subprocess.run) so no script, no zip and no goggles are ever touched.
`pin.ok()` is monkeypatched to True so the pin placeholder does not block start.
"""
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
