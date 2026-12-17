"""Train 1.7.1 keeps both rules at once: the e3t device with the layout Goggles 3 and Integra share is asked for its
model (00/ff) by the console and the bridge path, and while DJI Assistant 2 runs nothing at all reaches the goggles
(PR #342: Assistant may be updating their firmware). So with Assistant open the e3t device gets not even the identity
request, on the console path and on the bridge path. Fakes only: no process of this PC is listed, no USB is opened.
"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / 'orchestrator', ROOT / 'tests'):
    sys.path.insert(0, str(p))

import hand_over  # noqa: E402
import shramko_goggles_link as sl  # noqa: E402
import test_e3t_goggles3 as e3t  # noqa: E402
import test_goggles3_hand_over as ho  # noqa: E402
import winpnp  # noqa: E402

ASSISTANT = [(11, 'DJIBrowser.exe', 'C:/DJI Assistant 2/DJIBrowser.exe'), (12, 'DJIService.exe', 'C:/x/DJIService.exe')]


@pytest.fixture
def rig(monkeypatch, tmp_path):
    r = ho.Rig(monkeypatch, tmp_path)
    r.nodes = e3t.field_nodes()
    r.device = ho.Device(ho.G3)              # without Assistant this device is asked and handed over (test_e3t_goggles3)
    closed = []
    monkeypatch.setattr(winpnp, 'dji_assistant_processes', lambda: list(ASSISTANT))
    monkeypatch.setattr(winpnp, '_post_wm_close', lambda pids: closed.append(('close', tuple(pids))) or 0)
    monkeypatch.setattr(winpnp, '_terminate', lambda pid: closed.append(('terminate', pid)) or True)
    r.closed = closed
    yield r
    hand_over.forget()


def nothing_reached_the_goggles(rig):
    return (rig.device.got_kinds() == [] and rig.handshakes == [] and rig.setups == [] and rig.usb0_calls == []
            and rig.closed == [])


def test_console_path_sends_not_even_the_identity_request_while_assistant_runs(rig):
    with pytest.raises(sl.Fatal) as stop:          # before the merge: the 00/ff request, then the Goggles 3 handshake
        rig.goggles3(bridge_run=False)
    assert type(stop.value).__name__ == 'AssistantOpen'
    assert str(stop.value) == sl.ASSISTANT_OPEN_TEXT
    assert nothing_reached_the_goggles(rig)


def test_bridge_path_sends_not_even_the_identity_request_while_assistant_runs(rig):
    stopped_with = rig.both()
    assert nothing_reached_the_goggles(rig)           # before the merge: asked twice, then the handshake
    assert stopped_with == sl.ASSISTANT_OPEN_TEXT
    assert sl.HAND_OVER_TEXT not in rig.said


def test_once_assistant_is_closed_the_e3t_device_is_asked_as_before(rig, monkeypatch):
    monkeypatch.setattr(winpnp, 'dji_assistant_processes', lambda: [])
    assert e3t.console(rig) == 'handshake'
    assert rig.device.got_kinds() == [ho.ASK] and rig.handshakes == ['zv902'] and rig.closed == []
