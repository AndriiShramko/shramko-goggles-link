"""One-button law for the Integra / Goggles 2 path: BridgeOpener opens MI_04 through whatever driver it
has. DJI's 5.x driver keeps goggles-bridge's own ControlUsb (byte for byte); WinUSB and DJI's 4.x / stock
libusb0 go through our own goggles_usb link; no driver / a foreign driver are refused here (the launcher
binds WinUSB before the run). Nothing in this file touches a real device."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'orchestrator'))

import bridge_goggles2 as bridge  # noqa: E402


def dev(service):
    return dict(bus_name='e3t', instance_id='USB\\VID_2CA3&PID_0020\\SIM', port='Port_#0003.Hub_#0002',
                code=None, verdict='not_zv902',
                nodes=[dict(id='USB\\VID_2CA3&PID_0020&MI_04\\SIM', mi=4, service=service, problem=0)])


class FakeLink:
    def __init__(self, busy=False):
        import goggles_usb; self.ep_out, self.ep_in = goggles_usb.EP_OUT, goggles_usb.EP_IN
        self.busy = busy
        self.opened = self.closed = False
        self.written = []

    def open(self):
        import goggles_usb
        if self.busy:
            raise goggles_usb.UsbBusy('held by another program')
        self.opened = True

    def write(self, data, timeout_ms=500):
        self.written.append(bytes(data))

    def read(self, length=65536, timeout_ms=100):
        return b''

    def close(self):
        self.closed = True


class FakeGoggles:
    def __init__(self, link):
        self.links = [link]


def opener(service, monkeypatch, link=None, by_name=False):
    d = dev(service)
    op = bridge.bridge_opener(up=type('U', (), {'usb': type('X', (), {'UsbTransportError': RuntimeError})})(),
                              dev=d, bus_name='e3t', pnp=lambda: [d])
    op.by_name = by_name
    if link is not None:
        import goggles_usb
        monkeypatch.setattr(goggles_usb.Goggles, '_open_windows', classmethod(lambda cls, *a, **k: FakeGoggles(link)))
    return op


def test_dji5_uses_the_unchanged_control_opener(monkeypatch):
    seen = {}
    monkeypatch.setattr(bridge, 'control_opener',
                        lambda up, ws, bn: (lambda dll: seen.update(dll=dll, opened='control')))
    opener('libusb0_device', monkeypatch)('x.dll')
    assert seen == {'dll': 'x.dll', 'opened': 'control'}


@pytest.mark.parametrize('service', ['WinUSB', 'libusb0_dji', 'libusb0'])
def test_winusb_and_other_libusb_go_through_our_link(service, monkeypatch):
    link = FakeLink()
    inner = opener(service, monkeypatch, link)('x.dll')
    assert isinstance(inner, bridge.LinkTransport) and link.opened
    inner.write(b'ab')
    assert link.written == [b'ab'] and inner.read() == b''
    inner.close()
    assert link.closed


def test_no_driver_and_foreign_driver_are_refused_without_install_words(monkeypatch):
    with pytest.raises(bridge.DeviceRefused):
        opener('', monkeypatch)('x.dll')
    with pytest.raises(bridge.DeviceRefused) as e:
        opener('libusbK', monkeypatch)('x.dll')
    assert 'install' not in str(e.value).lower() and 'assistant' not in str(e.value).lower()


def test_a_lost_link_becomes_the_engines_retry_error(monkeypatch):
    import goggles_usb

    class Gone(FakeLink):
        def write(self, data, timeout_ms=500):
            raise goggles_usb.UsbGone('cable pulled')

    inner = opener('WinUSB', monkeypatch, Gone())('x.dll')
    with pytest.raises(RuntimeError) as e:          # the fake up.usb.UsbTransportError (engine reconnects)
        inner.write(b'x')
    assert 'cable pulled' in str(e.value)


def test_a_busy_claim_at_open_is_a_bridge_busy(monkeypatch):
    with pytest.raises(bridge.BusyClaim):
        opener('WinUSB', monkeypatch, FakeLink(busy=True))('x.dll')
