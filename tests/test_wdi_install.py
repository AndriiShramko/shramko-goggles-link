"""Tests for orchestrator/wdi_install.py (the libwdi ctypes wrapper).

No test reads this PC's USB bus and none installs a driver: the wrapper's device-listing and
install paths need a plugged device + elevation, so they are covered on the tester's machine.
What is checked here is the part that is pure logic — the driver-type constants, the ctypes
layout of ``wdi_device_info`` (a wrong field order would silently corrupt every call), the DLL
lookup, the error surface, and — when a built ``libwdi.dll`` is present — that libwdi really can
prepare a libusb0 package (INF + amd64\\libusb0.sys) for the goggles' VID:PID without hardware.
"""
import ctypes as C
import os

import pytest

import wdi_install


class _FakeLib:
    """The few libwdi entry points the thin wrappers touch, so they can be tested without a DLL."""

    def __init__(self):
        self.log_level = None

    def wdi_strerror(self, rc):
        return ('fake-%d' % rc).encode()

    def wdi_is_driver_supported(self, driver_type, driver_info):
        return 1 if driver_type == wdi_install.DRIVER_LIBUSB0 else 0

    def wdi_set_log_level(self, level):
        self.log_level = level
        return 0


def test_driver_constants_match_libwdi_header():
    assert (wdi_install.DRIVER_WINUSB, wdi_install.DRIVER_LIBUSB0, wdi_install.DRIVER_LIBUSBK,
            wdi_install.DRIVER_CDC, wdi_install.DRIVER_USER) == (0, 1, 2, 3, 4)
    assert set(wdi_install.DRIVER_NAMES) == {0, 1, 2, 3, 4}


def test_device_info_layout_matches_c_struct():
    # enum wdi_driver_type / struct wdi_device_info order from libwdi.h; a reorder here would
    # misread every field libwdi fills.
    assert [name for name, _ in wdi_install.WDI_DEVICE_INFO._fields_] == [
        'next', 'vid', 'pid', 'is_composite', 'mi', 'desc', 'driver', 'device_id',
        'hardware_id', 'compatible_id', 'upper_filter', 'driver_version']
    if C.sizeof(C.c_void_p) == 8:                       # x64: 5 pointers/ull after 24 bytes of head
        assert C.sizeof(wdi_install.WDI_DEVICE_INFO) == 80
    dev = wdi_install.WDI_DEVICE_INFO()
    dev.vid, dev.pid, dev.mi = 0x2CA3, 0x0020, 4
    assert (dev.vid, dev.pid, dev.mi) == (0x2CA3, 0x0020, 4)


def test_find_dll_returns_a_path_or_the_bare_name():
    assert isinstance(wdi_install._find_dll(), str) and wdi_install._find_dll()


def test_missing_dll_fails_with_a_build_hint(monkeypatch):
    monkeypatch.setattr(wdi_install, '_LIB', None)
    monkeypatch.setattr(wdi_install, '_find_dll', lambda: 'definitely-not-here.dll')
    with pytest.raises(wdi_install.WdiError) as err:
        wdi_install._lib()
    assert 'build_libwdi.py' in str(err.value)


def test_strerror_decodes_libwdi_text(monkeypatch):
    monkeypatch.setattr(wdi_install, '_LIB', _FakeLib())
    assert wdi_install.strerror(-15) == 'fake--15'


def test_is_driver_supported_returns_a_bool(monkeypatch):
    monkeypatch.setattr(wdi_install, '_LIB', _FakeLib())
    assert wdi_install.is_driver_supported(wdi_install.DRIVER_LIBUSB0) is True
    assert wdi_install.is_driver_supported(wdi_install.DRIVER_WINUSB) is False


def test_set_log_level_reaches_libwdi(monkeypatch):
    fake = _FakeLib()
    monkeypatch.setattr(wdi_install, '_LIB', fake)
    wdi_install.set_log_level(4)
    assert fake.log_level == 4


def test_real_dll_prepares_a_libusb0_package_for_the_goggles(tmp_path):
    try:
        lib = wdi_install._lib()
    except wdi_install.WdiError:
        pytest.skip('libwdi.dll not built — run packaging/build_libwdi.py')
    if not wdi_install.is_driver_supported(wdi_install.DRIVER_LIBUSB0):
        pytest.skip('this libwdi.dll was built without the libusb0 driver files')
    dev = wdi_install.WDI_DEVICE_INFO()
    dev.vid, dev.pid, dev.desc = 0x2CA3, 0x0020, b'DJI Goggles'
    prep = wdi_install.WDI_OPTIONS_PREPARE_DRIVER()
    prep.driver_type = wdi_install.DRIVER_LIBUSB0
    rc = lib.wdi_prepare_driver(C.byref(dev), os.path.abspath(str(tmp_path)).encode(),
                                b'goggles.inf', C.byref(prep))
    assert rc == 0, wdi_install.strerror(rc)
    assert (tmp_path / 'goggles.inf').is_file()
    assert (tmp_path / 'amd64' / 'libusb0.sys').is_file()
    assert (tmp_path / 'amd64' / 'libusb0.dll').is_file()