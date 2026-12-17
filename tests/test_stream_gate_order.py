"""T1 (lead decisions 14.12 night): run_session's two start refusals and their order. DJI Assistant 2 is asked first;
while it is open or cannot be listed (unknown is handled as open), the Analog FPV gate is never called. With no
Assistant, the analog gate refuses with 'analog_busy' for this session's --goggles bus. Nothing starts in any case.
No adb, no goggles."""
import pytest

import shramko_goggles_link as app  # noqa: F401 - puts orchestrator/ on sys.path
import winpnp
from gui import stream


class Core:
    def launcher(self):
        return app


def _session(monkeypatch, assistant, gate='after_try'):
    asked = []

    def listing():
        if assistant == 'unknown':
            raise winpnp.AssistantUnknown('test')
        return [(4242, 'DJI Assistant 2.exe', 'C:/x/DJI Assistant 2.exe')] if assistant == 'open' else []
    monkeypatch.setattr(winpnp, 'dji_assistant_processes', listing)
    # 172-c m3: run_session asks the gate again with the yes before the P1 question (a yes passes only Keep)
    monkeypatch.setattr(stream, '_analog_gate', lambda bus=None, pause_ok=False: (
        None if pause_ok and gate == 'keep' else gate) if pause_ok else (asked.append(bus) or gate))
    started = []
    s = stream.Session(Core(), emit=lambda n, p: started.append(n))
    return s, asked, started


@pytest.mark.parametrize('assistant, want', [('open', 'assistant_open'), ('unknown', 'assistant_unknown')])
@pytest.mark.parametrize('gate', ['after_try', 'busy', 'keep', 'power_cycle'])
def test_assistant_refuses_first_and_the_analog_gate_is_never_asked(monkeypatch, assistant, want, gate):
    s, asked, started = _session(monkeypatch, assistant, gate)
    r = s.run_session('picture', ['--goggles', 'usb:1-2'])
    assert r['ok'] is False and r['error']['code'] == want, r
    assert asked == []
    assert not s.busy() and started == []


@pytest.mark.parametrize('gate', ['after_try', 'busy', 'keep', 'power_cycle'])
def test_with_no_assistant_the_analog_gate_refuses_for_this_bus(monkeypatch, gate):
    s, asked, started = _session(monkeypatch, 'none', gate)
    r = s.run_session('picture', ['--goggles', 'usb:1-2'])
    want = 'analog_pause' if gate == 'keep' else 'analog_busy'      # 172-keep-screen: Keep asks P1, nothing starts
    assert r['ok'] is False and r['error']['code'] == want, r
    assert asked == ['usb:1-2']
    assert not s.busy() and started == []


def test_with_no_assistant_and_no_goggles_option_the_gate_is_asked_without_a_bus(monkeypatch):
    s, asked, started = _session(monkeypatch, 'none')
    r = s.run_session('picture', [])
    assert r['ok'] is False and r['error']['code'] == 'analog_busy', r
    assert asked == [None]
    assert not s.busy() and started == []
