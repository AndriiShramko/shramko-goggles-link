# SPDX-License-Identifier: AGPL-3.0-or-later
"""Lane 187-n3-whole: the real-hardware DevicePort for orchestrator/n3_screen.py.

n3_screen.py is the faithful OpenN3Display v0.6.3 chain; this module is the one place that
talks to a real DJI Goggles N3. Developer access is turned on exactly the way OpenN3Display
v0.6.3 does it -- USB-direct over the MI_04 control interface, no RNDIS -- and the driver and
WinUSB pieces are the proven ones shared with the Goggles 3 / analog paths, not a new guess:

  * driver (D4, one-button law): bind the in-box WinUSB driver on the DUML interface ourselves
    (winpnp.bind_winusb); never Zadig, never "run as administrator by hand". A person's own
    driver is remembered and can be given back.
  * developer access (187-n3-rework): the OpenN3Display v0.6.3 bring-up, USB-direct. Open the
    MI_04 control channel over the WinUSB driver we bound (n3_adb.open_link, WinUSB first, never
    Zadig/libusb0) and run v0.6.3's own enable command (n3_screen.ENABLE_ADB_CMD: boot-adb.sh,
    else the sys.usb.config toggle that adds `adb` to the gadget) through the blackbox command
    handler -- the same USB RCE OpenN3Display's run_in_dji_services uses. No RNDIS network, no nc
    listener, no host-address step and no pre-existing shell, so it reaches a FACTORY N3 (where
    the old nc-on-RNDIS channel never answered, larynai). adb then answers over USB; a reboot
    returns the goggles to stock (sys.usb.config is not persisted). This replaces the earlier
    nc-on-RNDIS enable, which depended on a 192.168.60.2 address a factory N3 does not offer.
  * transport = usb-adb (D1 default): the video is forwarded over the adb link to 127.0.0.1:5572,
    so it needs no address of its own; adb itself now runs over USB (the composition carries adb),
    not over TCP/RNDIS. No path asks the person to install anything or to set an address.
    rndis-tcp (video straight to 192.168.60.2:5572) stays in n3_screen as the fallback.
  * shell / push / adb forward: orchestrator/deploy_goggles3.Adb over the USB adb device
    (unpinned while the N3 is the one device on adb, as v0.6.3's _goggles_serial is).
  * encoder tests: orchestrator/n3_encode.py (OpenN3Display's own sender first, then FFmpeg).

NOT proven here: nothing in this file was run against a real N3 (no goggles on this PC). The
chain it drives is proven faithful by the twin (tests/test_n3_screen_twin.py); the driver step
(WinUSB bound by us) and the control-channel open over that WinUSB driver are law-compliant by
construction (no Zadig, no libusb0), but the on-wire developer-enable and the resulting picture
are NOT validated on an N3 from here. The sys.usb.config toggle reintroduced by matching v0.6.3
(the earlier D2/B-063 decision had avoided it; it is the only way to reach adb over USB without
RNDIS) needs a real-N3 run -- see the report to the lead. A first N3 owner's run is the next
step (no-device.md rule 4); see docs/wip/187-n3-whole.md.

Credit: OpenN3Display (nitinbngowda), GPL-3.0-or-later, tag v0.6.3.
"""
from __future__ import annotations

import os
import re
import sys
import time

import n3_screen


# adb.exe's own words for "I asked no device", on a line of their own.
NOBODY_ASKED = re.compile(r"(?m)^(?:adb: )?error: (?:more than one device|device '[^']*' not found|"
                          r"no device with transport id)")


class RealN3Device(n3_screen.DevicePort):
    """A DevicePort backed by OpenN3Display v0.6.3's USB-direct bring-up: developer access is
    turned on over the MI_04 control interface and adb then answers over USB (no RNDIS network)."""

    def __init__(self, firmware=None, log=n3_screen.say):
        self.firmware = firmware
        self.kept = None                # the launcher's question "is Analog kept on them?": a text, or ""
        self._known = False             # every check passed: these are the N3, and we may change something
        self.log = log
        self._adb = None               # deploy_goggles3.Adb over the USB adb device, set lazily
        self._dev_access_ok = False     # enable_developer_access is idempotent: it runs once
        self.monitor = (0, 0)           # the screen to test: its number for OpenN3Display's sender, and for FFmpeg
        self.dda_device_args = ()        # ffmpeg -init_hw_device args when the monitor is on a second graphics card
        self._encoder_why = {}          # the last encoder test: mode -> why it does not work here

    # -- helpers --
    def _ensure_adb(self):
        if self._adb is None:
            import deploy_goggles3 as deploy
            # serial=None: plain USB adb to the single device. v0.6.3 keeps its _goggles_serial empty "while the
            # goggles are the only device on adb". n3_adb.refuse_usb keeps other DJI goggles away, not a phone with
            # USB debugging: `shell` then finds the N3 among them (_pin).
            self._adb = deploy.Adb(deploy.find_adb(log=self.log))
        return self._adb

    # -- DevicePort: driver --
    def _mi04(self):
        """The DUML control interface node (MI_04) of the goggles, or None."""
        import winpnp
        import goggles_usb
        return next((n for n in winpnp.usb_nodes() if n.get("mi") == goggles_usb.DUML_MI), None)

    def usb_state(self):
        """'ready' if the DUML control interface (MI_04) is on WinUSB, 'needs_driver' if it needs
        binding, 'absent'/'no_interface' otherwise. Read-only."""
        if sys.platform != "win32":
            return "unknown"
        try:
            import winpnp
            nodes = winpnp.usb_nodes()
            if not winpnp.dji_devices(nodes):
                return "absent"
            node = self._mi04()
            if node is None:
                return "no_interface"
            return "ready" if (node.get("service") or "").lower() == "winusb" else "needs_driver"
        except Exception:  # noqa: BLE001
            return "unknown"

    def bind_winusb(self):
        """Bind the in-box WinUSB driver on the DUML control interface (MI_04) ourselves (D4, one-button
        law), through the launcher's elevated helper -- one Windows "Yes", never Zadig, never a typed
        instruction. A no-op when MI_04 is already on WinUSB (no second prompt). The control channel
        (n3_adb.open_link) then opens over that WinUSB driver."""
        try:
            if self.usb_state() == "ready":
                return True, ""
            node = self._mi04()
            if node is None:
                return False, "The goggles' control interface was not found on USB."
            import shramko_goggles_link as launcher
            ok = launcher.setup_winusb(node["id"], "WinUsb Device", "N3 control interface")
            return (True, "") if ok else (False, "The USB driver for the goggles was not set up.")
        except Exception as exc:  # noqa: BLE001
            return False, "Could not set up the USB driver: %s" % (type(exc).__name__)

    # -- DevicePort: developer access (OpenN3Display v0.6.3 USB-direct bring-up) --
    def enable_developer_access(self):
        """Idempotent. Turns root session ADB on the OpenN3Display v0.6.3 way, USB-direct.

        Order (device.py enable_adb_session -> run_in_dji_services): the firmware gate (before ANY
        USB activity, bug B-063), one N3 alone on USB (device-safety), bind WinUSB on MI_04 (D4, so
        the control channel opens over OUR driver, never Zadig), then run v0.6.3's exact enable
        command (n3_screen.ENABLE_ADB_CMD) over the MI_04 control interface via the blackbox command
        handler. That adds `adb` to the USB composition, so adb answers over USB (driverless forward
        to 127.0.0.1); no RNDIS network, no nc listener, no host address and no pre-existing shell,
        which is why it reaches a factory N3. The chain (enable_adb_session) then polls adb for uid=0.
        A reboot returns the goggles to stock (sys.usb.config is not persisted)."""
        if self._dev_access_ok:
            return True, ""
        import n3_adb
        import n3_firmware
        # Bug B-063: the firmware gate runs before ANY USB activity on every firmware but the
        # confirmed-picture ones (01.00.0900 / 01.00.0400).
        refusal = n3_firmware.gate_refusal(self.firmware)
        if refusal:
            return False, refusal
        # Device-safety: one DJI Goggles N3 alone on USB, or nothing is sent to it.
        why = n3_adb.refuse_usb()
        if why:
            return False, why
        ok, msg = self.bind_winusb()                     # WinUSB before the FIRST open over MI_04
        if not ok:
            return False, msg
        code = self._enable_adb_over_usb(n3_screen.ENABLE_ADB_CMD)
        if code:
            return False, ("The goggles' USB control channel did not accept the developer-access "
                           "command, so developer access could not be turned on.")
        self._dev_access_ok = True
        return True, ""

    def run_in_dji_services(self, cmd):
        """OpenN3Display v0.6.3 run_in_dji_services, over our USB RCE: run `cmd` in the dji_services context.
        Used by the chain's ensure_scratch to relabel /data/local/tmp on a fresh N3 (ADB root cannot relabel a
        shell_data_file folder; dji_services can). (rc, err); rc 0 = the command was delivered over MI_04."""
        code = self._enable_adb_over_usb(cmd, what="the folder unlock")
        if code:
            return 1, "the goggles' USB control channel could not be opened"
        return 0, ""

    def _enable_adb_over_usb(self, enable_cmd, what="developer access enable"):
        """Run `enable_cmd` once over the MI_04 control interface via the blackbox command handler
        (OpenN3Display v0.6.3 run_in_dji_services, adapted to our USB RCE). Returns 0 when the
        command was sent, 1 when the channel could not be opened. Opens nothing on any network; the
        link is closed before adb re-enumerates. The reply may never arrive -- the sys.usb.config
        toggle drops USB bulk IN mid-request as the gadget rebuilds (v0.6.3: "Errno 32 Pipe error"
        expected) -- so no reply is NOT a failure; the chain's adb poll is the authoritative check."""
        import duml
        import n3_adb
        try:
            link = n3_adb.open_link(self.log)
        except Exception as exc:  # noqa: BLE001 - cable/power/driver: a clean stop, the message is plain
            self.log("[n3] %s" % exc)
            return 1
        # The handler runs `busybox df | grep <payload>` via system(); the bare `foo;` prefix turns
        # the grep into a no-op and `;` begins the real command (duml.N3_PREFIX convention).
        payload = duml.N3_PREFIX + ";" + enable_cmd
        try:
            link.write(duml.n3_cmd_pkt(payload), timeout_ms=1500)
            reply = b""
            deadline = time.monotonic() + 2.0
            while time.monotonic() < deadline:
                try:
                    chunk = link.read(65536, 250)
                except Exception:  # noqa: BLE001 - bulk IN dropped as the composition rebuilds (adb toggle)
                    break
                if chunk:
                    reply += chunk
            self.log("[n3] %s sent over USB (MI_04): %s"
                     % (what, duml.describe_n3_replies(reply) or "USB re-enumerating for adb"))
        except Exception as exc:  # noqa: BLE001 - expected: the enable drops USB bulk IN mid-request
            self.log("[n3] USB re-enumerating after %s (%s); waiting for the goggles over USB"
                     % (what, type(exc).__name__))
        finally:
            try:
                link.close()
            except Exception:
                pass
        return 0

    # -- DevicePort: shell / push / forward over real adb --
    @staticmethod
    def _pin(adb):
        """Several devices on adb: take the one that says it is an N3 (device.py _find_goggles). True = found.

        Not found keeps the old target: a command for goggles that went away must reach nobody, not the phone. By
        serial, because adb counts its transport ids from 1 again after a restart of its server; by transport id only
        when the serial is missing or two devices share it."""
        there = [(s, adb._transport_of(d)) for s, state, d in adb.devices() if state == "device"]
        n3 = [(s, t) for s, t in there if "zv300" in adb.product_of(s, t)]
        if len(n3) != 1:
            return False
        serial, transport = n3[0]
        by_serial = " " not in serial and [s for s, _t in there].count(serial) == 1
        adb.serial, adb.transport = serial, None if by_serial else transport
        return True

    def shell(self, cmd, timeout=20.0):
        adb = self._ensure_adb()
        wait = int(max(1, timeout))
        r = adb._run(["shell", cmd], timeout=wait)
        # with these answers adb ran nothing, so the command can safely be sent again
        if r.returncode and NOBODY_ASKED.search(r.stderr or "") and self._pin(adb):
            r = adb._run(["shell", cmd], timeout=wait)
        return r.returncode, (r.stdout or "") + (r.stderr or "")

    def before_change(self):
        """Every check passed, adb answers: only now can the kept Analog be seen (up to 1.9.1 it was asked while the
        goggles were still coming back on USB, and the answer was always "nothing")."""
        why = self.kept() if self.kept else ""
        self._known = not why
        return why

    def emergency_restore(self, timeout=2.5):
        """The console window is being closed: the DJI screen back and our receiver gone, in one command over the adb of
        this run. Up to 1.9.1 it went to a network channel this path never opens. Before the first change: nothing."""
        if self._known:
            rc, _out = self.shell("setprop dji.glasses_service 1; pkill -9 -f '%s' 2>/dev/null; rm -rf %s"
                                  % (n3_screen.RX_PGREP, n3_screen.DEVICE_SCRATCH), timeout=timeout)
            if rc:
                self.log("[n3] could not reach the goggles to restore on close; switch them off and on.")

    def adb_forward(self, local_port, remote_port):
        try:
            self._ensure_adb().forward(local_port)   # tcp:p -> tcp:p
            return True, ""
        except Exception as exc:  # noqa: BLE001
            return False, "adb forward failed: %s" % (type(exc).__name__)

    def adb_remove_forward(self, local_port):
        try:
            self._ensure_adb()._run(["forward", "--remove", "tcp:%d" % local_port], timeout=5)
        except Exception:
            pass

    def push_file(self, data, remote_path):
        import tempfile
        tmp = None
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=".bin") as tf:
                tf.write(data)
                tmp = tf.name
            self._ensure_adb().push(tmp, remote_path)
            return True, ""
        except Exception as exc:  # noqa: BLE001
            # review 1.10.1 point 2: keep adb's own reason (e.g. a permission denial on a locked folder), not just
            # the exception type, so the N3 report names the cause.
            return False, (str(exc).strip()[:300] or type(exc).__name__)
        finally:
            if tmp:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass

    # -- DevicePort: network (rndis-tcp), encoder, ffmpeg, receiver --
    def ping_host(self, host):
        import subprocess
        flag = "-n" if sys.platform == "win32" else "-c"
        try:
            r = subprocess.run(["ping", flag, "1", host], capture_output=True, timeout=5)
            return r.returncode == 0
        except Exception:
            return False

    def ensure_host_ip(self):
        import n3_adb
        return n3_adb.ensure_host_ip(log=self.log)

    def detect_encoder(self, only="", first=True, skip=()):
        """The encoder modes that work on this PC, best first (n3_encode.detect). [] = none; the chain then stops before
        anything on the goggles changes. 1.8.7 to 1.9.1 asked about Intel only, 1.10.0 about FFmpeg's encoders only."""
        import n3_encode
        try:
            got, self._encoder_why = n3_encode.detect(self.find_ffmpeg, only=only, first=first, skip=skip,
                                                             log=self.log, monitor=self.monitor,
                                                             device_args=self.dda_device_args)
        except SystemExit as exc:
            raise RuntimeError(str(exc)) from None      # a failed check: nothing was changed on the goggles
        return got

    def encoder_reasons(self):
        return self._encoder_why

    def encoder_fps(self, encoder, wanted):
        """The processor gets a rate it keeps up with; a graphics card the usual one."""
        if encoder.split("/")[0] != "x264":
            return wanted
        import n3_encode
        fps, ms = n3_encode.processor_fps(self.find_ffmpeg(), wanted)
        self.log("[n3] the processor encodes: %s ms a picture in the test, so %d pictures a second" % (ms, fps))
        return fps

    def find_sender(self):
        import n3_encode
        return n3_encode.sender_path()

    def receiver_bytes(self):
        import deploy_goggles3 as deploy
        return (deploy.DIST_N3_VIDEO0 / "n3_video0_rx").read_bytes()

    def connect_stream(self, host, port):
        import socket
        return socket.create_connection((host, port), timeout=6)

    def find_ffmpeg(self):
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), "eyepiece-pc"))
        import eyepiece_pc as ep
        return ep.find_ffmpeg()

    # -- stop --
    def on_stop(self):
        """Called by run_screen's finally. The DJI screen is brought back by the chain's
        restore_stock_ui over USB adb; the MI_04 control link was already closed right after the
        enable, and the sys.usb.config composition change is session-only (a reboot returns the
        goggles to stock, v0.6.3), so there is nothing to undo here. Kept, and exception-safe, so
        a future revert step can be added without changing run_screen's finally."""
        return None


def choose_monitor(cfg, text=None, log=n3_screen.say, analyse=None):
    """The monitor of this session into `cfg`: `text` as --monitor takes it (a number of --list-monitors or a name), without
    it the main one, as on Goggles 3. OpenN3Display counts desktop screens over all graphics cards, FFmpeg per card. When
    the list cannot be read, or has no such monitor, the first screen stays."""
    try:
        if analyse is None:
            sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "eyepiece-pc"))
            import autotune
            analyse = autotune.analyse
        monitors = analyse()["monitors"]
        wanted = str(text or "").strip().lower()
        mon = next((m for m in monitors if (str(m["index"]) == wanted or wanted in
                    (m["name"].lower(), m["name"].lower().split("\\")[-1]) if wanted else m["primary"])), None)
        if mon is None:
            log("[n3] there is no monitor %r here: the first one is shown" % text if wanted else
                "[n3] Windows names no main monitor: the first one is shown")
            return
        cfg.output_idx, cfg.dda_output_idx = mon["index"], mon["ddagrab_output_idx"] or 0
        # The monitor's graphics card. ddagrab's output_idx is per adapter; a monitor on DXGI adapter != 0 is
        # captured only when ffmpeg is told that adapter (-init_hw_device d3d11va=dda:N -filter_hw_device dda),
        # so carry those args too. Without them ffmpeg grabs adapter 0 and shows the wrong screen (autotune).
        adapter = int(mon.get("ddagrab_adapter") or 0)
        cfg.dda_device_args = () if adapter == 0 else ("-init_hw_device", "d3d11va=dda:%d" % adapter,
                                                       "-filter_hw_device", "dda")
        if len(monitors) > 1:
            log("[n3] monitor %d of %d: %dx%d on %s" % (mon["index"] + 1, len(monitors), mon["width"], mon["height"], mon["adapter"]))
    except Exception as exc:  # noqa: BLE001 - the picture of the first screen is better than none
        log("[n3] the monitors could not be read (%s): the first one is shown" % type(exc).__name__)


def run_screen(firmware=None, encoder=None, log=n3_screen.say, dev=None, monitor=None):
    """Entry the launcher calls for the N3 picture button: drive the v0.6.3 chain over real hardware.

    The firmware gate has already refused off-list firmware before this is reached (launcher). Default
    transport = usb-adb (D1: the video is forwarded over the adb link to 127.0.0.1, no address step of
    its own); the control adb is the proven bring-up over the stock link (the PC's address is DHCP'd on
    fw 0900, else one Windows "Yes" -- never a typed address, never administrator). `dev` reuses a
    device the launcher already prepared (enable is idempotent), so the Keep pre-flight and the chain
    share one bring-up. n3_screen brings the DJI screen back on every exit.
    """
    cfg = n3_screen.N3ScreenConfig(transport="usb-adb")
    if encoder:
        cfg.encoder = encoder
    choose_monitor(cfg, monitor, log=log)
    if dev is None:
        dev = RealN3Device(firmware=firmware, log=log)
    dev.monitor = (cfg.output_idx, cfg.output_idx if cfg.dda_output_idx is None else cfg.dda_output_idx)
    dev.dda_device_args = tuple(cfg.dda_device_args)
    screen = n3_screen.N3Screen(dev, cfg, log=log)
    try:
        return screen.run()
    finally:
        dev.on_stop()
