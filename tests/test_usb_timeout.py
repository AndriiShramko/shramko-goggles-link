"""A USB transfer that times out is not a disconnect (from PR #12 by JF-Belanger, `UsbTimeout` / `_is_timeout`).

libusb reports a timeout as USBTimeoutError, errno 60 (macOS, seen live by Zeyphers), errno 110 (Linux), backend
code -7 / -116 or the text "Operation timed out". Before this change a WRITE timeout raised UsbGone, and the enable
step reads UsbGone as "the goggles dropped off the bus = service mode switched", so a packet that never went out was
reported as a successful enable. No goggles: a fake PyUSB device raises the errors.
"""
import pytest

usb_core = pytest.importorskip('usb.core')

import duml  # noqa: E402
import goggles_usb  # noqa: E402


def _timeouts():
    return [usb_core.USBTimeoutError('Operation timed out', errno=60),
            usb_core.USBError('[Errno 60] Operation timed out', errno=60),
            usb_core.USBError('[Errno 110] Operation timed out', errno=110),
            usb_core.USBError('LIBUSB_ERROR_TIMEOUT', error_code=-7),
            usb_core.USBError('libusb0-dll:err [_usb_reap_async] timeout error', error_code=-116)]


def _gone():
    return usb_core.USBError('No such device (it may have been disconnected)', error_code=-4, errno=19)


class FakeDev:
    def __init__(self, write_error=None, read_error=None):
        self.write_error, self.read_error, self.written = write_error, read_error, []

    def write(self, ep, data, timeout=None):
        if self.write_error is not None:
            raise self.write_error
        self.written.append(bytes(data))
        return len(data)

    def read(self, ep, length, timeout=None):
        raise self.read_error if self.read_error is not None else usb_core.USBTimeoutError('Operation timed out',
                                                                                             errno=60)


class FakeLink(goggles_usb.Libusb0Link):
    def open(self):
        pass

    def close(self):
        pass


def _link(dev, code=None):
    link = FakeLink(dev, 0, 0x01, 0x81, 'libusb-1.0')
    link.model_code = code
    return link


@pytest.mark.parametrize('error', _timeouts(), ids=['USBTimeoutError', 'errno60', 'errno110', 'code-7', 'code-116'])
def test_write_timeout_raises_usb_timeout_not_usb_gone(error):
    with pytest.raises(goggles_usb.UsbTimeout):
        _link(FakeDev(write_error=error)).write(b'\x55')


def test_write_on_a_vanished_device_is_still_usb_gone():
    with pytest.raises(goggles_usb.UsbGone):
        _link(FakeDev(write_error=_gone())).write(b'\x55')


@pytest.mark.parametrize('error', _timeouts(), ids=['USBTimeoutError', 'errno60', 'errno110', 'code-7', 'code-116'])
def test_read_timeout_is_still_nothing_yet(error):
    assert _link(FakeDev(read_error=error)).read(64, 1) == b''


def test_read_on_a_vanished_device_is_still_usb_gone():
    with pytest.raises(goggles_usb.UsbGone):
        _link(FakeDev(read_error=_gone())).read(64, 1)


def test_enable_packet_that_timed_out_is_not_reported_as_service_mode_nor_as_a_refusal(monkeypatch):
    """Lead 27 (adversary major-1): a timed-out 0x64 while the goggles stay is no answer either way. enable() keeps
    main's True so the launcher checks again after 2 s and re-sends; only the log tells the truth."""
    monkeypatch.delenv(duml.DEV_SCAN_ENV, raising=False)
    monkeypatch.setattr(goggles_usb.time, 'sleep', lambda s: None)
    monkeypatch.setattr(goggles_usb, 'ENABLE_WAIT_MS', 30)
    dev = FakeDev(write_error=usb_core.USBTimeoutError('Operation timed out', errno=60))
    link = _link(dev, 'zv902')
    g = goggles_usb.Goggles([link])
    assert g._send_and_wait(link, duml.enable_plan()['enable'], 30, lambda s: None) is None
    lines = []
    assert g._run_enable(link, duml.enable_plan(), lines.append) is True
    assert not any('service mode enabled' in line for line in lines)
    assert not any('did not switch' in line for line in lines)
    assert any('not a refusal' in line for line in lines)
    assert dev.written == []


def test_enable_packet_that_went_out_while_the_goggles_stayed_is_still_a_refusal(monkeypatch):
    monkeypatch.delenv(duml.DEV_SCAN_ENV, raising=False)
    monkeypatch.setattr(goggles_usb.time, 'sleep', lambda s: None)
    monkeypatch.setattr(goggles_usb, 'ENABLE_WAIT_MS', 30)
    dev = FakeDev()
    link = _link(dev, 'zv902')
    lines = []
    assert goggles_usb.Goggles([link])._run_enable(link, duml.enable_plan(), lines.append) is False
    assert any('did not switch' in line for line in lines)
    assert dev.written == [duml.enable_plan()['enable']]


def test_enable_write_timed_out_and_the_goggles_left_the_bus_is_service_mode(monkeypatch):
    monkeypatch.delenv(duml.DEV_SCAN_ENV, raising=False)
    monkeypatch.setattr(goggles_usb.time, 'sleep', lambda s: None)
    dev = FakeDev(write_error=usb_core.USBTimeoutError('Operation timed out', errno=60))
    link = _link(dev, 'zv902')
    lines = []
    assert goggles_usb.Goggles([link])._send_and_wait(link, duml.enable_plan()['enable'], 30, lines.append) is None
    dev.read_error = _gone()
    assert goggles_usb.Goggles([link])._send_and_wait(link, duml.enable_plan()['enable'], 5000, lines.append) is True
    assert any('service mode enabled' in line for line in lines)


def test_handshake_write_timeout_ends_the_handshake_quietly():
    link = _link(FakeDev(write_error=usb_core.USBTimeoutError('Operation timed out', errno=60)), 'zv902')
    assert goggles_usb.Goggles([link])._handshake(link, duml.enable_plan()) == b''


def test_identity_request_that_timed_out_skips_the_link_like_before(monkeypatch):
    """Not from #12 (main's identity request came later): a timed-out 00/ff skips the link, as UsbGone did."""
    monkeypatch.setattr(goggles_usb.time, 'sleep', lambda s: None)
    dev = FakeDev(write_error=usb_core.USBTimeoutError('Operation timed out', errno=60))
    lines = []
    with pytest.raises(RuntimeError, match='did not answer on USB'):
        goggles_usb.Goggles([_link(dev)]).enable(log=lines.append)
    assert dev.written == [] and not any('service mode enabled' in line for line in lines)
