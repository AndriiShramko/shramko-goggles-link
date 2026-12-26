"""WinUsbLink.write reports a short USB write as a failure (screen safety: bytes that went out
cannot be taken back, so a partial write must never look like success). Parity with goggles_bridge
ControlUsb's short-write guard and the bridge path's partial-write rule."""
import ctypes as C
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'orchestrator'))

if sys.platform != 'win32':
    pytest.skip('WinUsbLink is Windows-only', allow_module_level=True)

import goggles_usb  # noqa: E402


class FakeWinUsb:
    """Stand-in for the winusb.dll calls WinUsbLink makes; reports `written` bytes back."""

    def __init__(self, written):
        self.written = written

    def WinUsb_WritePipe(self, wh, ep, data, length, n_ref, ovl):
        C.cast(n_ref, C.POINTER(C.c_uint32))[0] = self.written
        return 1


def _link(written):
    link = object.__new__(goggles_usb.WinUsbLink)
    link.ep_out = goggles_usb.EP_OUT
    link.wh = C.c_void_p(1)
    link._timeouts = {goggles_usb.EP_OUT: 500}   # preset so _timeout sends no pipe-policy call
    link.w = FakeWinUsb(written)
    return link


def test_full_write_is_accepted():
    payload = b'\x00' * 4096
    _link(len(payload)).write(payload)        # no exception: the whole frame went out


def test_short_write_raises():
    payload = b'\x00' * 4096
    with pytest.raises(goggles_usb.UsbGone) as e:
        _link(100).write(payload)
    assert 'short' in str(e.value).lower() and '100' in str(e.value) and '4096' in str(e.value)
