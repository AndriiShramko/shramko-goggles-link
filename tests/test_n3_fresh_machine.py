"""A FRESH machine (the owner's fury): DJI's MI_04 control interface is present but driverless, no
libusb0, nothing installed by hand. The N3 picture button must bind the in-box WinUSB driver itself
(one Windows "Yes") and open its control channel over that driver -- and NEVER show a Zadig / libusb0
install instruction, a "run as administrator", or a "type this address" step (BLOCKER 1 + 2).

These drive the real code at two seams:
  * n3_adb.open_link over a driverless-then-WinUSB MI_04 (the control-channel opener), and its final
    "could not open" message, assert no forbidden text appears -- the exact string the adversary flagged.
  * RealN3Device.enable_developer_access on a fresh machine binds WinUSB BEFORE the first open and
    reaches adb with no forbidden line in anything the user would see.
The opaque USB command channel itself is a stand-in (an object with .open()); nothing here reproduces
its wire protocol.
"""
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "orchestrator"))

import n3_adb  # noqa: E402
import n3_transport  # noqa: E402

# What no user-reachable line of the N3 button may ever contain.
FORBIDDEN = re.compile(r"zadig|libusb0|administrator|by hand|set 192\.168|type .*address|\bwinget\b|\bchoco\b", re.I)

MI04 = n3_adb.DUML_MI if hasattr(n3_adb, "DUML_MI") else 4


def _assert_clean(lines):
    for line in lines:
        assert not FORBIDDEN.search(line or ""), "forbidden install/admin/address text: %r" % line


class _FakeLink:
    """Stand-in for the opaque USB control channel: it opens and that is all the test needs."""
    def __init__(self, *a, **k):
        self.label = "MI_04"
    def open(self):
        return None


def test_open_link_over_winusb_shows_no_zadig(monkeypatch):
    if sys.platform != "win32":
        pytest.skip("open_link is Windows-only")
    import goggles_usb
    import winpnp
    node = {"id": "USB\\VID_2CA3&PID_0051\\X", "mi": goggles_usb.DUML_MI, "service": "winusb"}
    monkeypatch.setattr(winpnp, "usb_nodes", lambda: [node])
    monkeypatch.setattr(winpnp, "interface_guids", lambda _id: ["{guid}"])
    monkeypatch.setattr(winpnp, "interface_path", lambda _g, _id: r"\\?\usb#path")
    monkeypatch.setattr(goggles_usb, "WinUsbLink", _FakeLink)
    said = []
    link = n3_adb.open_link(log=said.append)
    assert isinstance(link, _FakeLink)                       # opened over WinUSB, not libusb0/Zadig
    assert any("WinUSB" in s for s in said)
    _assert_clean(said)


def test_open_link_final_error_names_no_zadig_or_libusb0(monkeypatch):
    """When the goggles do not answer at all, the only message a person sees is a plain
    cable/power one -- never a Zadig or libusb0 install instruction (the adversary's finding 1)."""
    if sys.platform != "win32":
        pytest.skip("open_link is Windows-only")
    import winpnp
    monkeypatch.setattr(winpnp, "usb_nodes", lambda: [])     # no WinUSB MI_04
    monkeypatch.setattr(n3_adb, "_libusb0_dlls", lambda log: [])   # no libusb0 drivers
    said = []
    with pytest.raises(n3_adb.ActivationError) as ei:
        n3_adb.open_link(log=said.append)
    _assert_clean([str(ei.value)])
    _assert_clean(said)


class _RecLink:
    """A fake MI_04 control link for the USB-direct enable: records writes, answers nothing."""
    def __init__(self):
        self.written = []
    def write(self, data, timeout_ms=0):
        self.written.append(bytes(data))
    def read(self, length=65536, timeout_ms=0):
        return b""
    def close(self):
        return None


def test_fresh_machine_preflight_binds_winusb_before_open_and_says_nothing_forbidden(monkeypatch):
    """Driverless MI_04, no libusb0: the bring-up binds WinUSB itself (one Windows "Yes"), and only
    AFTER that binds does it open the MI_04 control channel to send the v0.6.3 enable command -- so
    open_link never reaches a Zadig branch. USB-direct: no RNDIS address step. Nothing the user sees
    carries a forbidden install/admin/address instruction."""
    import goggles_usb
    import winpnp
    import shramko_goggles_link as launcher

    state = {"bound": False, "setup_args": None}
    node = {"id": "USB\\VID_2CA3&PID_0051\\X", "mi": goggles_usb.DUML_MI, "service": ""}

    def usb_nodes():
        n = dict(node)
        n["service"] = "winusb" if state["bound"] else ""
        return [n]

    monkeypatch.setattr(winpnp, "usb_nodes", usb_nodes)
    monkeypatch.setattr(winpnp, "dji_devices", lambda nodes: nodes)
    monkeypatch.setattr(sys, "platform", "win32")

    def fake_setup(instance_id, model, why):
        state["bound"] = True
        state["setup_args"] = (instance_id, model, why)
        return True
    monkeypatch.setattr(launcher, "setup_winusb", fake_setup)

    said = []
    dev = n3_transport.RealN3Device(firmware="01.00.0900", log=said.append)

    events = []
    # fw 01.00.0900 passes the real firmware gate; one N3 alone on USB is stubbed so refuse_usb does
    # not read the PnP list here. open_link records the driver state at open time, proving WinUSB was
    # bound FIRST (a fresh machine would otherwise reach the Zadig branch).
    monkeypatch.setattr(n3_adb, "refuse_usb", lambda *a, **k: None)
    monkeypatch.setattr(n3_adb, "open_link",
                        lambda log=None: (events.append(("open", dev.usb_state())), _RecLink())[1])

    ok, msg = dev.enable_developer_access()
    assert ok, msg
    assert state["bound"] is True                                 # WinUSB was bound by us
    assert state["setup_args"][0] == node["id"]                   # on the goggles' MI_04
    assert events == [("open", "ready")]                          # opened only after the bind
    _assert_clean(said)
