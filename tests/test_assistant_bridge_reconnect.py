"""Goggles 2 / Integra path (adversary 13.12.2026, M1): DJI Assistant 2 is checked before every open of the goggles,
a reconnect of the engine included, as the Goggles 3 path checks it at every reach_service_mode round. Fakes only: no
USB device, no process list of this PC, no goggles-bridge engine (a stand-in engine drives the real run_bridge in its
simulated mode)."""
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'orchestrator'))
sys.path.insert(0, str(ROOT / 'eyepiece-pc'))
sys.path.insert(0, str(ROOT))

import bridge_goggles2 as bridge  # noqa: E402
import duml  # noqa: E402
import shramko_goggles_link as sl  # noqa: E402
import winpnp  # noqa: E402

FLAG = '--experimental-bridge'
ASSISTANT = [(4321, 'DJI Assistant 2.exe', 'C:/Program Files (x86)/DJI Product/DJI Assistant 2/DJI Assistant 2.exe')]


def dev():
    return dict(bus_name='e3t', instance_id='USB\\VID_2CA3&PID_0020\\SIM', port='Port_#0003.Hub_#0002', code=None,
                verdict='not_zv902', layout={4: 'ff/43/01'}, nodes=[{'id': 'SIM-MI04', 'mi': 4}])


def reply(text, seq):
    body = bytes([0x3C, 0x2A, seq & 0xFF, seq >> 8, 0xC0, 0x00, 0xFF, 0x00]) + text
    return bytes(duml.frame(body))


class Link:
    """A fake inner transport: records writes, answers each identity request with ZV901 (Integra: no consent)."""

    def __init__(self):
        self.writes, self.pending, self.closed = [], [], False

    def write(self, data):
        data = bytes(data)
        self.writes.append(data)
        if data[9:11] == b'\x00\xff':
            self.pending.append(reply(b'E3T ZV901 AC', data[6] | data[7] << 8))

    def read(self, timeout_ms=100):
        return self.pending.pop(0) if self.pending else b''

    def close(self):
        self.closed = True


class UsbError(Exception):
    """Stands for goggles_bridge.usb_transport.UsbTransportError (the engine retries it)."""


def test_the_factory_opens_nothing_while_assistant_runs_and_stays_refused():
    running, opened = list(ASSISTANT), []
    up = types.SimpleNamespace(usb=types.SimpleNamespace(UsbTransportError=UsbError))
    factory = bridge.transport_factory(up, 'e3t', 'Port_#0003.Hub_#0002', None, pnp=lambda *a: [dev()],
                                       open_inner=lambda dll: opened.append(dll) or Link(),
                                       assistant=lambda: list(running))
    with pytest.raises(bridge.AssistantRefused):
        factory('x.dll')
    running.clear()                                     # closed again: this run still opens nothing
    with pytest.raises(bridge.AssistantRefused):
        factory('x.dll')
    assert opened == [] and factory.state['refused_as'] is bridge.AssistantRefused


def test_a_bridge_reconnect_opens_nothing_once_assistant_runs(monkeypatch, tmp_path):
    """The bridge path asks once before run_bridge; every reconnect of the engine (a replug, a power cycle) opens the
    goggles again. A reconnect after Assistant was opened must open nothing, and the run ends with AssistantOpen."""
    import device_profiles
    running = []
    monkeypatch.setattr(winpnp, 'dji_assistant_processes', lambda: list(running))
    monkeypatch.setattr(winpnp, 'dji_devices', lambda *a: [dev()])
    monkeypatch.setattr(winpnp, 'close_dji_assistant', lambda *a, **k: pytest.fail('nothing is closed on this path'))
    monkeypatch.setattr(sl, 'say', lambda text='': None)
    monkeypatch.setattr(sl, 'log_only', lambda text: None)
    monkeypatch.setattr(sl, 'environment_report', lambda: '')
    monkeypatch.setattr(bridge, 'wait_for_device', lambda *a, **k: dev())
    monkeypatch.setattr(device_profiles, 'dispatch', lambda code, verdict, experimental=False: 'bridge')
    monkeypatch.setitem(sys.modules, 'eyepiece_pc', types.SimpleNamespace(find_ffmpeg=lambda: 'C:/ff/ffmpeg.exe'))
    links, seen = [], {}

    def open_link(dll):
        links.append(Link())
        return links[-1]

    class Engine:
        """The upstream engine as far as this test needs it: a session, the goggles drop, it reconnects."""

        def __init__(self, settings, log_path, stop_event=None, **kw):
            self.open, self.stop = kw['transport_factory'], stop_event

        def run(self):
            self.open('x.dll')                     # the first open of the session: no Assistant
            running.extend(ASSISTANT)              # the person opens Assistant to update these goggles
            try:
                self.open('x.dll')                 # the engine's reconnect after a replug
            except Exception as e:  # noqa: BLE001 - the engine swallows it; run_bridge still ends with it
                seen['refused'], seen['stop'] = e, self.stop.is_set()
    up = types.SimpleNamespace(root=Path('.'), usb=types.SimpleNamespace(UsbTransportError=UsbError),
                               session=types.SimpleNamespace(SessionError=type('SE', (Exception,), {})))
    up.engine = types.SimpleNamespace(
        BridgeEngine=Engine,
        BridgeSettings=lambda dll, ffmpeg, **kw: types.SimpleNamespace(windows=True, fps=60, bitrate_mbps=16,
                                                                       capture='gfxcapture', encoder='nvenc'),
        encoder_command=lambda s: ['ffmpeg', '-c:v', 'h264_nvenc', '-bf', '0', '-bufsize', '100000'])
    real_run = bridge.run_bridge

    def run_bridge(d, argv, say, log_only, **kw):       # bridge_path's own arguments, plus the simulated upstream
        kw.update(log_dir=tmp_path, up=up, transport=open_link, console_close=lambda on_close: (lambda: None))
        return real_run(d, argv, say, log_only, **kw)
    monkeypatch.setattr(bridge, 'run_bridge', run_bridge)
    with pytest.raises(sl.AssistantOpen) as e:
        sl.bridge_path([FLAG])
    assert str(e.value) == sl.ASSISTANT_OPEN_TEXT
    assert len(links) >= 1 and links[0].writes, 'the first open did not happen: the rig is broken'
    assert len(links) == 1, 'the reconnect opened the goggles and sent the identity request while DJI Assistant 2 ran'
    assert isinstance(seen['refused'], bridge.AssistantRefused) and seen['stop'] is True


# ---- lead decision A1 (14.12): a check that fails is handled as "DJI Assistant 2 runs" ------------------------------

def test_a_failed_check_opens_nothing_and_stays_refused():
    tries, opened = [], []

    def check():
        tries.append(1)
        if len(tries) == 1:
            raise OSError('the process list of this PC could not be read')
        return []
    up = types.SimpleNamespace(usb=types.SimpleNamespace(UsbTransportError=UsbError))
    factory = bridge.transport_factory(up, 'e3t', 'Port_#0003.Hub_#0002', None, pnp=lambda *a: [dev()],
                                       open_inner=lambda dll: opened.append(dll) or Link(), assistant=check)
    with pytest.raises(bridge.AssistantRefused) as e:
        factory('x.dll')
    assert 'Could not check whether DJI Assistant 2 is running' in str(e.value)
    with pytest.raises(bridge.AssistantRefused):        # the check would work now: this run still opens nothing
        factory('x.dll')
    assert opened == [] and len(tries) == 1


def test_the_bridge_path_says_why_when_the_check_failed(monkeypatch):
    import device_profiles
    monkeypatch.setattr(winpnp, 'dji_assistant_processes', lambda: [])
    monkeypatch.setattr(winpnp, 'dji_devices', lambda *a: [dev()])
    monkeypatch.setattr(winpnp, 'close_dji_assistant', lambda *a, **k: pytest.fail('nothing is closed on this path'))
    monkeypatch.setattr(sl, 'say', lambda text='': None)
    monkeypatch.setattr(sl, 'log_only', lambda text: None)
    monkeypatch.setattr(sl, 'environment_report', lambda: '')
    monkeypatch.setattr(bridge, 'wait_for_device', lambda *a, **k: dev())
    monkeypatch.setattr(device_profiles, 'dispatch', lambda code, verdict, experimental=False: 'bridge')
    monkeypatch.setitem(sys.modules, 'eyepiece_pc', types.SimpleNamespace(find_ffmpeg=lambda: 'C:/ff/ffmpeg.exe'))

    def run_bridge(*a, **k):                            # the engine's factory refused a reconnect: check failed
        kind = getattr(bridge, 'AssistantUnknownRefused', bridge.AssistantRefused)
        raise kind('Could not check whether DJI Assistant 2 is running: nothing more is sent to the goggles.')
    monkeypatch.setattr(bridge, 'run_bridge', run_bridge)
    with pytest.raises(sl.AssistantOpen) as e:
        sl.bridge_path([FLAG])
    assert str(e.value) == ('Could not check whether DJI Assistant 2 is running. Close it if it is open, then start '
                            'again.')
