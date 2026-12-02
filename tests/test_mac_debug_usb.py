"""mac/debug_usb.py sends its handshake only to a Goggles 3 (device-safety rule 2).

The script runs against a fake PyUSB device, through the libusb-1.0 path macOS and Linux use.
No USB device is opened."""
import runpy
import sys
import types
from pathlib import Path

import duml
import goggles_usb
import pytest

SCRIPT = Path(__file__).resolve().parents[1] / 'mac' / 'debug_usb.py'
RNDIS, STORAGE, BULK = (0xE0, 1, 3), (8, 6, 0x50), (0xFF, 0x43, 1)
N3_LAYOUT = [(0, RNDIS, [0x81]), (2, STORAGE, [0x02, 0x83]), (3, BULK, [0x03, 0x84]), (4, BULK, [0x04, 0x85])]
BULK_ONLY = [(3, BULK, [0x03, 0x84]), (4, BULK, [0x04, 0x85])]


class FakeInterface(list):
    def __init__(self, number, triple, endpoints):
        super().__init__(types.SimpleNamespace(bEndpointAddress=e, bmAttributes=2) for e in endpoints)
        self.bInterfaceNumber, self.bAlternateSetting = number, 0
        self.bInterfaceClass, self.bInterfaceSubClass, self.bInterfaceProtocol = triple


def _run(monkeypatch, product, layout):
    """Run the script on one fake device; return the packets it wrote."""
    sent = []
    usb, core, util = (types.ModuleType(n) for n in ('usb', 'usb.core', 'usb.util'))

    class USBError(OSError):
        pass

    class USBTimeoutError(USBError):
        pass

    class Device:
        bus, address, port_numbers, iProduct = 1, 2, (1,), 2

        def get_active_configuration(self):
            return [FakeInterface(*i) for i in layout]

        def is_kernel_driver_active(self, number):
            return False

        def write(self, endpoint, data, timeout=0):
            sent.append(bytes(data))
            return len(data)

        def read(self, endpoint, length, timeout=0):
            raise USBTimeoutError('timed out')

    device = Device()
    core.USBError, core.USBTimeoutError = USBError, USBTimeoutError
    core.find = lambda find_all=False, **ids: [device] if find_all else device
    util.get_string = lambda dev, index: product
    util.claim_interface = util.release_interface = lambda dev, interface: None
    usb.core, usb.util = core, util
    for name, module in (('usb', usb), ('usb.core', core), ('usb.util', util)):
        monkeypatch.setitem(sys.modules, name, module)
    monkeypatch.delenv('SHRAMKO_GOGGLES', raising=False)
    monkeypatch.setattr(sys, 'path', list(sys.path))        # the script adds orchestrator/ to it
    wanted = {(p.ep_out, p.ep_in | 0x80) for p in duml.enable_plan()['ports']}
    # open() takes the Windows path on Windows; the script is for the libusb-1.0 one
    monkeypatch.setattr(goggles_usb.Goggles, 'open', classmethod(lambda cls: cls._open_libusb1(wanted)))
    runpy.run_path(str(SCRIPT))
    return sent


@pytest.mark.parametrize('product', ['Goggles_N3-FAKE', 'DJI Goggles_N3', ''])
def test_nothing_is_sent_to_an_n3(monkeypatch, capsys, product):
    assert _run(monkeypatch, product, N3_LAYOUT) == []
    assert 'no handshake sent' in capsys.readouterr().out


def test_an_unknown_device_gets_only_the_identity_request(monkeypatch, capsys):
    assert _run(monkeypatch, '', BULK_ONLY) == [duml.identity_pkt()]
    assert 'no handshake sent' in capsys.readouterr().out


def test_a_goggles_3_still_gets_the_handshake(monkeypatch):
    sent = _run(monkeypatch, 'Goggles3-FAKE', BULK_ONLY)
    assert sent == [bytes(p) for p in duml.enable_plan()['handshake'][:3]]
