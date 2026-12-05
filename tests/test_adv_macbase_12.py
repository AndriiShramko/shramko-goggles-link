"""Adversary (intake stage 4) for the PR #12 parts: the tests of its major-1 (a timed-out enable write is not a refusal).

Windows libusb0 (libusb-win32): a write that waited out its timeout comes back as backend code -116 with
"[_usb_reap_async] timeout error"; a vanished device as "reaping request failed, win error: A device attached
to the system is not functioning." (docs/wip/goggles2-live-evidence/pr73-goggles2/step6-cable-pulled.txt:20).
"""
import pytest

usb_core = pytest.importorskip('usb.core')

import duml  # noqa: E402
import goggles_usb  # noqa: E402

TIMEOUT = 'libusb0-dll:err [_usb_reap_async] timeout error'
GONE = ('libusb0-dll:err [_usb_reap_async] reaping request failed, win error: '
        'A device attached to the system is not functioning.')


class Dev:
    """Writes follow `writes` (None = accepted, else the error); every read after a write raises `read_error`."""

    def __init__(self, writes, read_error):
        self.writes, self.read_error, self.sent = list(writes), read_error, 0

    def write(self, ep, data, timeout=None):
        self.sent += 1
        err = self.writes.pop(0) if self.writes else None
        if err is not None:
            raise err
        return len(data)

    def read(self, ep, length, timeout=None):
        raise self.read_error


class Link(goggles_usb.Libusb0Link):
    def open(self):
        pass

    def close(self):
        pass


def _link(dev):
    link = Link(dev, 0, 0x01, 0x81, 'libusb0_device.dll')
    link.model_code = 'zv902'
    return link


def test_enable_write_timed_out_then_goggles_dropped_off_the_bus_is_service_mode(monkeypatch):
    """The enable write timed out and the goggles are gone right after: that is the switch.
    PR: _send_and_wait returns False without one read -> _run_enable 'did not switch' -> launcher Fatal
    ('The goggles refused the service-mode command') while the goggles are in service mode."""
    monkeypatch.delenv(duml.DEV_SCAN_ENV, raising=False)
    monkeypatch.setattr(goggles_usb.time, 'sleep', lambda s: None)
    dev = Dev([usb_core.USBError(TIMEOUT, -116)], usb_core.USBError(GONE, -5))
    link = _link(dev)
    lines = []
    assert goggles_usb.Goggles([link])._send_and_wait(link, duml.enable_plan()['enable'], 300, lines.append)
    assert any('service mode enabled' in line for line in lines)


def test_one_transient_enable_write_timeout_is_not_a_refusal(monkeypatch):
    """main: a timed-out 0x64 returned True, the launcher re-checked adb after 2 s and re-sent 0x64 (retry).
    PR: the same timeout returns False, which shramko_goggles_link.py reach_service_mode turns into
    Fatal 'refused the service-mode command' - no retry. A second 0x64 that goes out must get its chance."""
    monkeypatch.delenv(duml.DEV_SCAN_ENV, raising=False)
    monkeypatch.setattr(goggles_usb.time, 'sleep', lambda s: None)
    dev = Dev([None, usb_core.USBError(TIMEOUT, -116)], usb_core.USBError(GONE, -5))
    link = _link(dev)
    # the drain before 0x64 reads; make the first reads quiet (timeout), later reads see the device gone
    reads = iter([usb_core.USBError(TIMEOUT, -116)] * 15)

    def read(ep, length, timeout=None):
        err = next(reads, None)
        raise err if err is not None else usb_core.USBError(GONE, -5)
    dev.read = read
    dev.writes = [usb_core.USBError(TIMEOUT, -116), None]   # 0x64 times out once, then goes out
    lines = []
    assert goggles_usb.Goggles([link])._run_enable(link, duml.enable_plan(), lines.append) is True
