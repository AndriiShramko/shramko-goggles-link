"""S3 (first pass): the driver and permission states a PC can be in when the N3 is plugged
in. Each must end either in the start proceeding (a picture) or in a clean return that asks
the person for nothing by hand (one-button law): no driver, WinUSB already, our own older
libusb0 driver, DJI's own driver, and the Windows permission prompt declined.

The chain's driver step (check_usb -> bind_winusb, D4) is exercised through a fake N3. We
never touch a real device. The one-button law is checked too: no user-facing message tells
the person to install anything, run Zadig, or run as administrator by hand.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "orchestrator"))

import n3_screen  # noqa: E402

RX = n3_screen.DEVICE_RX
PIN = n3_screen.RECEIVER_SHA256
PORT_HEX = "%04X" % n3_screen.VIDEO_PORT

BANNED = ("zadig", "brew install", "pip install", "winget", "apt install",
          "assistant 2", "run as administrator", "by hand", "install it on the device page")


class StateN3(n3_screen.DevicePort):
    """A fake N3 whose USB driver state and WinUSB-bind outcome are set per test."""

    def __init__(self, usb="ready", bind_ok=True, bind_msg=""):
        self.trace = []
        self._usb = usb
        self._bind_ok = bind_ok
        self._bind_msg = bind_msg
        self._adb_on = False
        self._rx_pushed = False
        self._ui_stopped = False
        self.clock = 0.0

    def usb_state(self):
        self.trace.append("usb_state")
        return self._usb

    def bind_winusb(self):
        self.trace.append("bind_winusb")
        if self._bind_ok:
            self._usb = "ready"
            return True, "WinUSB ready"
        return False, self._bind_msg

    def shell(self, cmd, timeout=20.0):
        self.trace.append("shell: " + cmd)
        if cmd.startswith("id; echo DEV="):
            return (0, "uid=0(root)") if self._adb_on else (0, "uid=2000(shell)")
        if cmd.startswith("echo DEV="):
            return (0, "DEV=e3t_zv300\nFW0=01.00.09.00\nFW1=\nFW2=\nFW3=29024\nFW4=")
        if cmd.startswith("(cd /data/local/tmp/odji"):
            return (0, "IDLE")
        if cmd.startswith("sha256sum %s" % RX):
            return (0, PIN) if self._rx_pushed else (0, "")
        if cmd.startswith("chmod 755 %s && sha256sum" % RX):
            return (0, PIN)
        if cmd.startswith("pgrep -f"):
            return (0, "")
        if cmd == "setprop dji.glasses_service 0":
            self._ui_stopped = True
            return (0, "")
        if cmd == "getprop init.svc.dji_glasses":
            return (0, "stopped") if self._ui_stopped else (0, "running")
        if cmd.startswith("grep -c 0x1c00"):
            return (0, "0")
        if cmd.startswith('grep -i ":%s' % PORT_HEX):
            return (0, "1: 00000000:15C4 ... 0A")
        if cmd == "setprop dji.glasses_service 1":
            self._ui_stopped = False
            return (0, "")
        if cmd == "getprop dji.glasses_service":
            return (0, "1")
        if cmd.startswith("grep -q 0x1c00"):
            return (0, "0")
        return (0, "")

    def enable_developer_access(self):
        self._adb_on = True
        return True, ""

    def detect_encoder(self, only="", first=True):
        return ["d3d11-nvenc"]

    def adb_forward(self, a, b):
        self.trace.append("adb-forward")
        return True, ""

    def adb_remove_forward(self, a):
        self.trace.append("adb-remove-forward")

    def ping_host(self, host):
        return True

    def receiver_bytes(self):
        return (ROOT / "goggles-mods" / "dist-n3-video0" / "n3_video0_rx").read_bytes()

    def push_file(self, data, path):
        self._rx_pushed = True
        return True, ""

    def ensure_host_ip(self):
        return "HASIP"

    def connect_stream(self, host, port):
        raise AssertionError("states test does not run the real stream")

    def sleep(self, s):
        pass

    def now(self):
        self.clock += 0.001
        return self.clock

    def find_ffmpeg(self):
        return "ffmpeg"


def _run(fake):
    screen = n3_screen.N3Screen(fake, n3_screen.N3ScreenConfig(transport="usb-adb"), log=lambda *_: None)
    return screen.start_receiver()


def _no_banned(msg):
    low = (msg or "").lower()
    bad = [b for b in BANNED if b in low]
    assert not bad, "user-facing message asks for a manual step: %r (%s)" % (bad, msg)


# -- states that reach the picture (the start proceeds to a listening receiver) --

def test_winusb_already_bound_proceeds():
    fake = StateN3(usb="ready")
    ok, msg = _run(fake)
    assert ok, msg
    assert "bind_winusb" not in fake.trace       # nothing to do; no driver change

def test_no_driver_binds_winusb_then_proceeds():
    fake = StateN3(usb="needs_driver", bind_ok=True)
    ok, msg = _run(fake)
    assert ok, msg
    assert "bind_winusb" in fake.trace           # we bind it ourselves (D4), no Zadig

def test_our_old_libusb0_is_rebound_to_winusb_then_proceeds():
    # An older version of ours left libusb0 on MI_04; usb_state reports it as needs_driver,
    # and we rebind it to WinUSB ourselves (replacing our own driver is allowed).
    fake = StateN3(usb="needs_driver", bind_ok=True)
    ok, msg = _run(fake)
    assert ok, msg
    assert "bind_winusb" in fake.trace

def test_dji_own_driver_is_rebound_to_winusb_then_proceeds():
    fake = StateN3(usb="needs_driver", bind_ok=True)
    ok, msg = _run(fake)
    assert ok, msg


# -- states that return cleanly, asking the person for nothing by hand --

def test_prompt_declined_returns_clean_with_no_display_change():
    fake = StateN3(usb="needs_driver", bind_ok=False, bind_msg="Windows permission wasn't given.")
    ok, msg = _run(fake)
    assert not ok
    _no_banned(msg)
    # The driver step failed first: the DJI screen was never touched.
    assert "shell: setprop dji.glasses_service 0" not in fake.trace
    assert "adb-forward" not in fake.trace

def test_goggles_absent_returns_clean():
    fake = StateN3(usb="absent")
    ok, msg = _run(fake)
    assert not ok
    _no_banned(msg)
    assert "shell: setprop dji.glasses_service 0" not in fake.trace

def test_otg_wired_on_returns_clean_asking_only_to_toggle_a_goggles_setting():
    fake = StateN3(usb="no_interface")
    ok, msg = _run(fake)
    assert not ok
    _no_banned(msg)
    assert "otg" in msg.lower()                   # a goggles menu toggle, not a PC install
    assert "shell: setprop dji.glasses_service 0" not in fake.trace
