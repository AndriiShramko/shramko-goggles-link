"""S2 twin: the N3 screen chain (orchestrator/n3_screen.py) must do, step for step,
what OpenN3Display v0.6.3 does. A fake N3 (USB state, shell, adb forward, sockets)
records every command, in order, with every wait; the recorded trace is compared
with a transcript of v0.6.3's chain. Nothing talks to a real device or network.

Negative control (test at the bottom): the earlier 1.8.x path (orchestrator/n3_video0.py)
driven through the same kind of fake does NOT match the v0.6.3 chain -- it never turns
session ADB on and never sets up the driverless USB forward -- so it fails this twin.
The whole file also fails on the lane base (n3_screen.py absent): neg_control.py proof.
"""
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "orchestrator"))

import n3_screen  # noqa: E402


RX = n3_screen.DEVICE_RX
SCRATCH = n3_screen.DEVICE_SCRATCH
LOG = n3_screen.DEVICE_LOG
PIN = n3_screen.RECEIVER_SHA256
PORT_HEX = "%04X" % n3_screen.VIDEO_PORT  # 15C4


class FakeN3(n3_screen.DevicePort):
    """A healthy N3 on firmware 01.00.0900 going cleanly through the whole chain.

    Returns each polled terminal condition on the first poll, so the trace is
    deterministic. Records every call the chain makes, in order.
    """

    # What a real N3 on 01.00.0900 says (report A-20261225-0005): the version with dots, the build on its own.
    PROPS = {"ro.product.device": "e3t_zv300", "dji.prop.external_version": "01.00.09.00",
             "ro.build.version.incremental": "29024"}

    def __init__(self, props=None):
        self.trace = []
        self._adb_on = False          # developer access starts off; enable_developer_access turns it on
        self._rx_pushed = False
        self._ui_stopped = False      # the DJI screen; setprop 0 stops it, setprop 1 brings it back
        self._props = dict(self.PROPS, **(props or {}))
        self.analog = ["IDLE\nAT="]          # the answers to "does Analog run?", the last one stays
        self.clock = 0.0
        self.menu_up = False                 # OpenN3Display's Settings > Analog menu session is up (gap B)
        self.scratch_locked = False          # a fresh N3 whose /data/local/tmp label blocks even root's mkdir (gap A)
        self.unlock_rc = 0                   # what run_in_dji_services (the relabel) returns
        self.unlock_clears = True            # whether a successful relabel actually frees the folder

    # -- recording helpers --
    def _rec(self, entry):
        self.trace.append(entry)

    # -- DevicePort --
    def shell(self, cmd, timeout=20.0):
        self._rec("shell: " + cmd)
        if cmd.startswith("id; echo DEV="):
            return (0, "uid=0(root) gid=0(root)") if self._adb_on else (0, "uid=2000(shell)")
        if cmd.startswith("echo DEV="):
            # like the goggles' own shell: every $(getprop X) becomes its value, so a glued question gets a glued answer
            said = re.sub(r"\$\(getprop ([\w.]+)\)", lambda m: self._props.get(m.group(1), ""), cmd)
            said = re.sub(r"\$\(cat /etc/dji_version[^)]*\)", "", said)
            return (0, "\n".join(part.strip()[len("echo "):] for part in said.split(";")))
        if cmd.startswith("m=0;"):
            return (0, "MENU=1") if self.menu_up else (0, "MENU=0")
        if cmd.startswith("(cd /data/local/tmp/odji"):
            return (0, self.analog.pop(0) if len(self.analog) > 1 else self.analog[0])
        if cmd.startswith("sha256sum %s" % RX):
            return (0, PIN) if self._rx_pushed else (0, "")
        if cmd == "id":
            return (0, "uid=0(root) gid=0(root)")
        if cmd.startswith("mkdir -p %s" % SCRATCH):
            return (1, "mkdir: '%s': Permission denied" % SCRATCH) if self.scratch_locked else (0, "")
        if cmd.startswith("chmod 755 %s && sha256sum" % RX):
            return (0, PIN)
        if cmd.startswith("pkill"):
            return (0, "")
        if cmd.startswith("pgrep -f"):
            return (0, "")                      # nothing of ours is running
        if cmd == "setprop dji.glasses_service 0":
            self._ui_stopped = True
            return (0, "")
        if cmd == "getprop init.svc.dji_glasses":
            return (0, "stopped") if self._ui_stopped else (0, "running")
        if cmd.startswith("grep -c 0x1c00"):
            return (0, "0")
        if cmd.startswith("nohup %s" % RX):
            return (0, "")
        if cmd.startswith('grep -i ":%s' % PORT_HEX):
            return (0, "   1: 00000000:15C4 00000000:0000 0A")   # LISTEN
        if cmd.startswith("tail -n"):
            return (0, "")
        if cmd.startswith("rm -rf"):
            return (0, "")
        if cmd == "setprop dji.glasses_service 1":
            self._ui_stopped = False
            return (0, "")
        if cmd == "getprop dji.glasses_service":
            return (0, "1")
        if cmd.startswith("grep -q 0x1c00"):
            return (0, "0")
        return (0, "")

    def enable_developer_access(self):
        self._rec("enable_developer_access")
        self._adb_on = True
        return True, ""

    def run_in_dji_services(self, cmd):
        self._rec("dji_services: " + cmd)
        if self.unlock_rc == 0 and self.unlock_clears:
            self.scratch_locked = False
        return self.unlock_rc, ("" if self.unlock_rc == 0 else "the goggles refused the relabel")

    def adb_forward(self, local_port, remote_port):
        self._rec("adb-forward: tcp:%d->tcp:%d" % (local_port, remote_port))
        return True, ""

    def adb_remove_forward(self, local_port):
        self._rec("adb-remove-forward: tcp:%d" % local_port)

    def ping_host(self, host):
        self._rec("ping: " + host)
        return True

    def usb_state(self):
        self._rec("usb_state")
        return "ready"

    def bind_winusb(self):
        self._rec("bind_winusb")
        return True, ""

    def detect_encoder(self, only="", first=True, skip=()):
        self._rec("detect_encoder: only=%r" % only)
        return ["d3d11-nvenc"]

    def receiver_bytes(self):
        self._rec("receiver_bytes")
        return (ROOT / "goggles-mods" / "dist-n3-video0" / "n3_video0_rx").read_bytes()

    def push_file(self, local_bytes, remote_path):
        self._rec("push: %d bytes -> %s" % (len(local_bytes), remote_path))
        self._rx_pushed = True
        return True, ""

    def ensure_host_ip(self):
        self._rec("ensure_host_ip")
        return "HASIP"

    def connect_stream(self, host, port):
        self._rec("connect_stream: %s:%d" % (host, port))
        raise AssertionError("the twin does not run the real stream")

    def sleep(self, seconds):
        self._rec("sleep: %g" % seconds)

    def now(self):
        self.clock += 0.001
        return self.clock

    def find_ffmpeg(self):
        return "ffmpeg"


# The v0.6.3 chain, transcribed step for step from OpenN3Display src/openn3display/
# {stream_checks,device}.py and adapted by this lane's decisions D1-D4, for the default
# usb-adb "Plug and play" transport. Written as LITERAL strings on purpose: it must not be
# derived from n3_screen's own constants, so if the module's command text, order or waits
# drift from this transcript the twin fails. Every command, in order, with every wait.
EXPECTED_USB_ADB = [
    # run_checks: usb (asks adb first: stream_checks.check_usb), adb(=enable developer access), compat, analog, encoder,
    # (network skipped)
    "shell: id; echo DEV=$(getprop ro.product.device)",
    "usb_state",
    "shell: id; echo DEV=$(getprop ro.product.device)",
    "enable_developer_access",
    "shell: id; echo DEV=$(getprop ro.product.device)",
    "shell: echo DEV=$(getprop ro.product.device); "
    "echo FW0=$(getprop dji.prop.external_version); "
    "echo FW1=$(getprop ro.dji.version); "
    "echo FW2=$(getprop ro.build.display.id); "
    "echo FW3=$(getprop ro.build.version.incremental); "
    "echo FW4=$(cat /etc/dji_version 2>/dev/null | head -n 1)",
    # check_analog, read-only: first refuse if OpenN3Display's own Settings > Analog menu session is up (gap B),
    # then the idle check for a running Analog. Both run before any change on the goggles.
    'shell: m=0; [ -e /vendor/mod_n3_menu.so ] && '
    '[ "$(getprop init.svc.dji_glasses)" = stopped ] && '
    '[ "$(grep -c 0x1c00 /proc/net/unix 2>/dev/null)" = 1 ] && m=1; echo MENU=$m',
    "shell: (cd /data/local/tmp/odji 2>/dev/null; busy=0; "
    "pgrep -f '[n]3_analog_disp|[s]2_sdr_daemon|[n]3_avc' >/dev/null && busy=1; "
    "[ -e analog-on ] && busy=1; "
    "for f in disp.pid sdr_daemon.pid; do p=$(cat $f 2>/dev/null); "
    '[ -n "$p" ] && [ -d "/proc/$p" ] && busy=1; done; '
    "if [ -f analog.status ]; then "
    "a=$(( $(date +%s) - $(stat -c %Y analog.status 2>/dev/null || echo 0) )); "
    '[ "$a" -lt 10 ] && busy=1; fi; '
    '[ "$busy" = 0 ] && echo IDLE); echo AT=$(stat -c %Y /data/local/tmp/odji/analog.status 2>/dev/null)',
    "detect_encoder: only=''",
    # sync_receiver: SHA before push, push, SHA after (D3 folder: our own shramko-n3)
    "receiver_bytes",
    # ensure_scratch (gap A): create the folder with a writable+executable check, BEFORE the current-SHA read.
    # A healthy N3 passes it in one command; a fresh N3 with the blocking label takes the relabel branch (new tests).
    "shell: mkdir -p /data/local/tmp/shramko-n3 && [ -w /data/local/tmp/shramko-n3 ] && [ -x /data/local/tmp/shramko-n3 ]",
    'shell: sha256sum /data/local/tmp/shramko-n3/n3_video0_rx 2>/dev/null | cut -d" " -f1',
    "push: 38000 bytes -> /data/local/tmp/shramko-n3/n3_video0_rx",
    'shell: chmod 755 /data/local/tmp/shramko-n3/n3_video0_rx && '
    'sha256sum /data/local/tmp/shramko-n3/n3_video0_rx | cut -d" " -f1',
    # verify_device_receiver: SHA again right before launch
    'shell: sha256sum /data/local/tmp/shramko-n3/n3_video0_rx 2>/dev/null | cut -d" " -f1',
    # stop any old receiver of ours (D3: by folder path; bracketed so it never matches the shell that runs it), and
    # before it the helper that brings the DJI screen back after a lost PC (device.py _stop_video0_receiver)
    "shell: pkill -f '[n]3_v0_restore' 2>/dev/null; pkill -f '[s]hramko-n3/n3_video0_rx' 2>/dev/null || true",
    "shell: pgrep -f '[s]hramko-n3/n3_video0_rx' 2>/dev/null",
    # stop_stock_ui
    "shell: setprop dji.glasses_service 0",
    "shell: getprop init.svc.dji_glasses",
    "shell: grep -c 0x1c00 /proc/net/unix 2>/dev/null",
    "sleep: 1",
    # launch receiver (OpenN3Display's exact argv)
    "shell: nohup /data/local/tmp/shramko-n3/n3_video0_rx --port 5572 --width 1920 --height 1080 "
    "--nframes 8 --max-queued 3 --hud > /data/local/tmp/shramko-n3/v0.log 2>&1 </dev/null &",
    # wait for LISTEN on TCP 5572 (0x15C4)
    'shell: grep -i ":15C4 .* 0A " /proc/net/tcp /proc/net/tcp6 2>/dev/null',
    # driverless USB-ADB forward (D1: no static IP, no Administrator)
    "adb-forward: tcp:5572->tcp:5572",
]

EXPECTED_RESTORE = [
    "shell: pkill -f '[n]3_v0_restore' 2>/dev/null; pkill -f '[s]hramko-n3/n3_video0_rx' 2>/dev/null || true",
    "shell: pgrep -f '[s]hramko-n3/n3_video0_rx' 2>/dev/null",
    "adb-remove-forward: tcp:5572",
    "shell: rm -rf /data/local/tmp/shramko-n3",
    "shell: setprop dji.glasses_service 1",
    "shell: getprop dji.glasses_service",
    "shell: getprop init.svc.dji_glasses",
    "shell: grep -q 0x1c00 /proc/net/unix 2>/dev/null; echo $?",
]


# The same chain for the shipped rndis-tcp transport (the proven bring-up, one host-address
# prompt): check_network sets the host address and pings instead of the USB forward; the video
# goes to 192.168.60.2. Literal transcript, independent of n3_screen's constants.
EXPECTED_RNDIS = [
    "shell: id; echo DEV=$(getprop ro.product.device)",
    "usb_state",
    "shell: id; echo DEV=$(getprop ro.product.device)",
    "enable_developer_access",
    "shell: id; echo DEV=$(getprop ro.product.device)",
    "shell: echo DEV=$(getprop ro.product.device); "
    "echo FW0=$(getprop dji.prop.external_version); "
    "echo FW1=$(getprop ro.dji.version); "
    "echo FW2=$(getprop ro.build.display.id); "
    "echo FW3=$(getprop ro.build.version.incremental); "
    "echo FW4=$(cat /etc/dji_version 2>/dev/null | head -n 1)",
    # check_analog, read-only: first refuse if OpenN3Display's own Settings > Analog menu session is up (gap B),
    # then the idle check for a running Analog. Both run before any change on the goggles.
    'shell: m=0; [ -e /vendor/mod_n3_menu.so ] && '
    '[ "$(getprop init.svc.dji_glasses)" = stopped ] && '
    '[ "$(grep -c 0x1c00 /proc/net/unix 2>/dev/null)" = 1 ] && m=1; echo MENU=$m',
    "shell: (cd /data/local/tmp/odji 2>/dev/null; busy=0; "
    "pgrep -f '[n]3_analog_disp|[s]2_sdr_daemon|[n]3_avc' >/dev/null && busy=1; "
    "[ -e analog-on ] && busy=1; "
    "for f in disp.pid sdr_daemon.pid; do p=$(cat $f 2>/dev/null); "
    '[ -n "$p" ] && [ -d "/proc/$p" ] && busy=1; done; '
    "if [ -f analog.status ]; then "
    "a=$(( $(date +%s) - $(stat -c %Y analog.status 2>/dev/null || echo 0) )); "
    '[ "$a" -lt 10 ] && busy=1; fi; '
    '[ "$busy" = 0 ] && echo IDLE); echo AT=$(stat -c %Y /data/local/tmp/odji/analog.status 2>/dev/null)',
    "detect_encoder: only=''",
    "ensure_host_ip",
    "ping: 192.168.60.2",
    "receiver_bytes",
    # ensure_scratch (gap A): create the folder with a writable+executable check, BEFORE the current-SHA read.
    # A healthy N3 passes it in one command; a fresh N3 with the blocking label takes the relabel branch (new tests).
    "shell: mkdir -p /data/local/tmp/shramko-n3 && [ -w /data/local/tmp/shramko-n3 ] && [ -x /data/local/tmp/shramko-n3 ]",
    'shell: sha256sum /data/local/tmp/shramko-n3/n3_video0_rx 2>/dev/null | cut -d" " -f1',
    "push: 38000 bytes -> /data/local/tmp/shramko-n3/n3_video0_rx",
    'shell: chmod 755 /data/local/tmp/shramko-n3/n3_video0_rx && '
    'sha256sum /data/local/tmp/shramko-n3/n3_video0_rx | cut -d" " -f1',
    'shell: sha256sum /data/local/tmp/shramko-n3/n3_video0_rx 2>/dev/null | cut -d" " -f1',
    "shell: pkill -f '[n]3_v0_restore' 2>/dev/null; pkill -f '[s]hramko-n3/n3_video0_rx' 2>/dev/null || true",
    "shell: pgrep -f '[s]hramko-n3/n3_video0_rx' 2>/dev/null",
    "shell: setprop dji.glasses_service 0",
    "shell: getprop init.svc.dji_glasses",
    "shell: grep -c 0x1c00 /proc/net/unix 2>/dev/null",
    "sleep: 1",
    "shell: nohup /data/local/tmp/shramko-n3/n3_video0_rx --port 5572 --width 1920 --height 1080 "
    "--nframes 8 --max-queued 3 --hud > /data/local/tmp/shramko-n3/v0.log 2>&1 </dev/null &",
    'shell: grep -i ":15C4 .* 0A " /proc/net/tcp /proc/net/tcp6 2>/dev/null',
    "ping: 192.168.60.2",
]


def test_twin_start_matches_openn3display_v063_rndis_chain():
    fake = FakeN3()
    screen = n3_screen.N3Screen(fake, n3_screen.N3ScreenConfig(transport="rndis-tcp"), log=lambda *_: None)
    ok, msg = screen.start_receiver()
    assert ok, msg
    assert screen.cfg.effective_host() == "192.168.60.2"
    assert fake.trace == EXPECTED_RNDIS, "\nGOT:\n  " + "\n  ".join(fake.trace)


def test_twin_start_matches_openn3display_v063_usb_adb_chain():
    fake = FakeN3()
    screen = n3_screen.N3Screen(fake, n3_screen.N3ScreenConfig(transport="usb-adb"), log=lambda *_: None)
    ok, msg = screen.start_receiver()
    assert ok, msg
    assert fake.trace == EXPECTED_USB_ADB, "\nGOT:\n  " + "\n  ".join(fake.trace)


def test_a_second_start_with_adb_up_never_asks_about_the_usb_driver():
    """stream_checks.check_usb: goggles that answer over adb need no driver step, so Windows asks nothing (1.10.0 did)."""
    fake = FakeN3()
    fake._adb_on = True
    ok, msg = n3_screen.N3Screen(fake, n3_screen.N3ScreenConfig(transport="usb-adb"), log=lambda *_: None).start_receiver()
    assert ok, msg
    assert not {"usb_state", "bind_winusb", "enable_developer_access"} & set(fake.trace)


def test_twin_restore_brings_the_dji_screen_back():
    fake = FakeN3()
    screen = n3_screen.N3Screen(fake, n3_screen.N3ScreenConfig(transport="usb-adb"), log=lambda *_: None)
    screen.start_receiver()
    fake.trace.clear()
    ok, msg = screen.restore_stock_ui()
    assert ok, msg
    assert fake.trace == EXPECTED_RESTORE, "\nGOT:\n  " + "\n  ".join(fake.trace)


def test_usb_adb_path_sets_no_network_address_and_no_ping():
    """D1: the default (plug and play) path never touches a host address or RNDIS ping."""
    fake = FakeN3()
    screen = n3_screen.N3Screen(fake, n3_screen.N3ScreenConfig(transport="usb-adb"), log=lambda *_: None)
    screen.start_receiver()
    joined = "\n".join(fake.trace)
    assert "ensure_host_ip" not in joined
    assert "ping:" not in joined
    assert "127.0.0.1" == screen.cfg.effective_host()


def test_firmware_and_device_checked_before_the_first_display_change():
    """The compat (device id + firmware) check must come before setprop dji.glasses_service 0."""
    fake = FakeN3()
    screen = n3_screen.N3Screen(fake, n3_screen.N3ScreenConfig(transport="usb-adb"), log=lambda *_: None)
    screen.start_receiver()
    compat = next(i for i, e in enumerate(fake.trace) if e.startswith("shell: echo DEV="))
    stop = next(i for i, e in enumerate(fake.trace) if e == "shell: setprop dji.glasses_service 0")
    push = next(i for i, e in enumerate(fake.trace) if e.startswith("push:"))
    assert compat < stop and compat < push


def test_encoder_settings_are_v063_verbatim_not_the_train181_mix():
    """The FFmpeg command line is v0.6.3's: qsv without the train-181 extras, bufsize 400K."""
    nvenc = " ".join(n3_screen.build_ffmpeg_cmd("ffmpeg", encoder="d3d11-nvenc"))
    assert "-preset p1" in nvenc and "-tune ull" in nvenc and "-zerolatency 1" in nvenc
    assert "-bufsize 400K" in nvenc and "-b:v 12M" in nvenc and "-g 120" in nvenc
    qsv = " ".join(n3_screen.build_ffmpeg_cmd("ffmpeg", encoder="qsv-zc"))
    assert "-profile:v" not in qsv and "-forced_idr" not in qsv and "-idr_interval" not in qsv and "-refs" not in qsv
    assert "-low_delay_brc 1" in qsv and "-bufsize 400K" in qsv


def test_disallowed_firmware_stops_at_compat_before_any_display_change():
    """Coord pt 3: the firmware check protects the goggles. A firmware with no confirmed picture
    stops the chain at the compat check, before the DJI screen is touched, and names 01.00.0900
    (never 'not supported')."""
    fake = FakeN3({"dji.prop.external_version": "01.00.11.00", "ro.build.version.incremental": "35105"})
    screen = n3_screen.N3Screen(fake, n3_screen.N3ScreenConfig(transport="usb-adb"), log=lambda *_: None)
    ok, msg = screen.start_receiver()
    assert not ok
    assert "01.00.0900" in msg and "not supported" not in msg.lower()
    assert "shell: setprop dji.glasses_service 0" not in fake.trace
    assert not any(e.startswith("push:") for e in fake.trace)


def _compat(props):
    return n3_screen.N3Screen(FakeN3(props), n3_screen.N3ScreenConfig(transport="usb-adb"),
                              log=lambda *_: None).check_compat()


@pytest.mark.parametrize("props, want", [
    ({}, "01.00.0900"),                                                             # the real answer (B-125)
    ({"dji.prop.external_version": "01.00.0900"}, "01.00.0900"),
    ({"dji.prop.external_version": "", "ro.dji.version": "01.00.0900"}, "01.00.0900"),
    ({"dji.prop.external_version": "", "ro.build.display.id": "zv300-user 10 V01.00.09.00_29024"}, "01.00.0900"),
    ({"dji.prop.external_version": "01.00.04.00", "ro.build.version.incremental": "20001"}, "01.00.0400"),
])
def test_b125_a_real_n3_passes_the_firmware_check(props, want):
    assert _compat(props) == (True, want)


@pytest.mark.parametrize("version", ["01.00.05.00", "01.00.10.00", "01.00.11.00", "01.00.1300", "01.00.90.00"])
def test_b125_another_firmware_is_still_refused_and_named(version):
    ok, msg = _compat({"dji.prop.external_version": version, "ro.build.version.incremental": "35105"})
    shown = version if version.count(".") == 2 else version[:8] + version[9:]
    assert not ok and "runs firmware %s." % shown in msg and "35105" not in msg


def test_goggles_that_do_not_name_themselves_are_not_touched():
    ok, msg = _compat({"ro.product.device": ""})
    assert not ok and "which model" in msg


@pytest.mark.parametrize("answers, runs", [
    (["AT="], True),                                        # a process runs, no status file
    (["AT=100", "AT=101"], True),                           # the file changes: a live session
    (["AT=100", "AT=100", "IDLE\nAT=100"], False),          # stopped a moment ago: wait, then go on
    (["AT=100"], True),                                     # still busy after 12 s
])
def test_a_running_analog_is_seen_and_a_stopped_one_is_not(answers, runs):
    fake = FakeN3()
    fake.analog = list(answers)
    ok, msg = n3_screen.N3Screen(fake, n3_screen.N3ScreenConfig(), log=lambda *_: None).check_analog()
    assert ok is not runs and ("Analog is running" in msg) is runs


def test_b125_other_goggles_are_refused_by_their_name():
    ok, msg = _compat({"ro.product.device": "e3t_zv902"})
    assert not ok and "e3t_zv902" in msg


def test_wire_framing_is_u32le_length_prefixed_and_idr_detected():
    au = n3_screen.AUD + b"\x00\x00\x01\x65rest"           # nal_unit_type 5 = IDR
    import struct
    framed = n3_screen.frame_au(au)
    assert framed[:4] == struct.pack("<I", len(au)) and framed[4:] == au
    nal_type, is_idr = n3_screen.analyze_au(au)
    assert is_idr == 1 and nal_type == 5


# ------------------------------------------------- gap A: a fresh N3 whose /data/local/tmp label blocks mkdir


def test_fresh_n3_with_the_blocking_label_is_unlocked_then_proceeds():
    """Gap A: on a fresh N3 /data/local/tmp can carry a label that denies even root's mkdir. The chain must
    relabel it through the dji_services context (v0.6.3 ensure_scratch) and go on. The relabel command is
    OpenN3Display's, aimed at our own folder, and never names odji (D3)."""
    fake = FakeN3()
    fake.scratch_locked = True            # mkdir is "Permission denied" as root until the relabel
    screen = n3_screen.N3Screen(fake, n3_screen.N3ScreenConfig(transport="usb-adb"), log=lambda *_: None)
    ok, msg = screen.start_receiver()
    assert ok, msg
    # The relabel went through dji_services, exactly OpenN3Display's command, aimed at our folder only.
    assert ("dji_services: " + n3_screen.UNLOCK_SCRATCH) in fake.trace
    assert "shramko-n3" in n3_screen.UNLOCK_SCRATCH and "odji" not in n3_screen.UNLOCK_SCRATCH
    # mkdir was tried, failed, the relabel ran, mkdir was retried and then the push happened: that order.
    create = "shell: mkdir -p /data/local/tmp/shramko-n3 && [ -w /data/local/tmp/shramko-n3 ] && [ -x /data/local/tmp/shramko-n3 ]"
    first = fake.trace.index(create)
    unlock = fake.trace.index("dji_services: " + n3_screen.UNLOCK_SCRATCH)
    second = fake.trace.index(create, first + 1)
    push = next(i for i, e in enumerate(fake.trace) if e.startswith("push:"))
    assert first < unlock < second < push


def test_fresh_n3_relabel_refused_stops_cleanly_without_touching_the_display():
    """Gap A refusal path: if dji_services refuses the relabel, the chain stops before any display change --
    the DJI screen is never stopped, nothing is pushed, and the message says the folder could not be unlocked."""
    fake = FakeN3()
    fake.scratch_locked = True
    fake.unlock_rc = 1                     # the goggles refuse the relabel
    screen = n3_screen.N3Screen(fake, n3_screen.N3ScreenConfig(transport="usb-adb"), log=lambda *_: None)
    ok, msg = screen.start_receiver()
    assert not ok
    assert "unlocking it failed" in msg
    assert "shell: setprop dji.glasses_service 0" not in fake.trace
    assert not any(e.startswith("push:") for e in fake.trace)
    assert not any("nohup" in e for e in fake.trace)


# ------------------------------------------------- gap B: OpenN3Display's Settings > Analog menu is up


def test_menu_up_is_refused_before_anything_on_the_goggles_is_changed():
    """Gap B: when OpenN3Display's own Analog menu session is up, the chain refuses with the plain sentence
    that names what is on and how to leave it (from their README). It must NOT stop, kill or change the menu,
    and must not reach any display change: assert the whole recorded command list has no such command."""
    fake = FakeN3()
    fake.menu_up = True
    screen = n3_screen.N3Screen(fake, n3_screen.N3ScreenConfig(transport="usb-adb"), log=lambda *_: None)
    ok, msg = screen.start_receiver()
    assert not ok
    assert msg == n3_screen.MENU_REFUSAL_TEXT
    assert "Settings > Analog" in msg and "Back" in msg and "not supported" not in msg.lower()
    # Nothing on the goggles was changed before the refusal: no screen stop/start, no receiver, no kill of any
    # dji_glasses/menu, no folder write, no forward. The only prior device traffic is the read-only checks and
    # the session-only, reboot-reversible developer-access enable needed to read state at all.
    forbidden = ("setprop dji.glasses_service", "push:", "nohup", "pkill", "killall", "mod_n3_menu",
                 "dji_services:", "mkdir -p /data/local/tmp/shramko-n3", "adb-forward", "rm -rf")
    for entry in fake.trace:
        # the read-only MENU detection may name mod_n3_menu.so; a *kill/stop* of it may not.
        if entry.startswith("shell: m=0;"):
            continue
        assert not any(bad in entry for bad in forbidden), entry
    assert any(e.startswith("shell: m=0;") for e in fake.trace)   # the menu WAS detected, read-only


def test_menu_off_proceeds_normally_after_the_read_only_menu_check():
    """Gap B, the other side: with no menu session up, the read-only menu check passes and the start proceeds
    all the way to the receiver, so the check never blocks a normal N3."""
    fake = FakeN3()                       # menu_up is False
    screen = n3_screen.N3Screen(fake, n3_screen.N3ScreenConfig(transport="usb-adb"), log=lambda *_: None)
    ok, msg = screen.start_receiver()
    assert ok, msg
    assert any(e.startswith("shell: m=0;") for e in fake.trace)                 # the check ran
    assert "shell: setprop dji.glasses_service 0" in fake.trace                 # and the start proceeded


# ------------------------------------------------- gap C: a monitor on a second graphics card


def _fake_analyse(adapter_index):
    """One monitor on DXGI adapter `adapter_index`, enriched as autotune.analyse() returns it."""
    def analyse():
        return {"monitors": [{"index": 1, "name": "\\\\.\\DISPLAY2", "width": 1920, "height": 1080,
                              "adapter": "Card %d" % adapter_index, "primary": False,
                              "ddagrab_adapter": adapter_index, "ddagrab_output_idx": 0}]}
    return analyse


def test_second_card_monitor_carries_the_ddagrab_adapter_into_the_ffmpeg_command():
    """Gap C: choose_monitor must keep the graphics card of a second-card monitor, and build_ffmpeg_cmd must
    select it with -init_hw_device in a -filter_complex graph (a `-f lavfi -i ddagrab` command silently grabs
    card 0). A card-0 monitor stays on the verbatim `-f lavfi` form."""
    import n3_transport
    # Second card (DXGI adapter 1): device args carried, output_idx is the per-adapter index (0 here).
    cfg = n3_screen.N3ScreenConfig(transport="usb-adb")
    n3_transport.choose_monitor(cfg, "1", log=lambda *_: None, analyse=_fake_analyse(1))
    assert tuple(cfg.dda_device_args) == ("-init_hw_device", "d3d11va=dda:1", "-filter_hw_device", "dda")
    assert cfg.dda_output_idx == 0
    cmd = n3_screen.build_ffmpeg_cmd("ffmpeg", "d3d11-nvenc", output_idx=cfg.dda_output_idx,
                                     dda_device_args=tuple(cfg.dda_device_args))
    assert "-init_hw_device" in cmd and "d3d11va=dda:1" in cmd and "-filter_hw_device" in cmd
    assert "-filter_complex" in cmd and "-f" in cmd and "lavfi" not in cmd
    assert "ddagrab=output_idx=0" in " ".join(cmd)
    # Card 0: no device args, the command is the verbatim lavfi form (byte-for-byte the upstream path).
    cfg0 = n3_screen.N3ScreenConfig(transport="usb-adb")
    n3_transport.choose_monitor(cfg0, "1", log=lambda *_: None, analyse=_fake_analyse(0))
    assert tuple(cfg0.dda_device_args) == ()
    cmd0 = n3_screen.build_ffmpeg_cmd("ffmpeg", "d3d11-nvenc", output_idx=cfg0.dda_output_idx,
                                      dda_device_args=tuple(cfg0.dda_device_args))
    assert "-init_hw_device" not in cmd0 and "lavfi" in cmd0


# -------------------------------------------------------------- negative control


def test_negative_control_the_earlier_1_8_x_path_is_not_the_v063_chain():
    """The earlier path (orchestrator/n3_video0.py) does not turn session ADB on and does not
    set up the driverless USB forward, so it cannot produce the v0.6.3 chain this twin requires."""
    import n3_video0

    sent = []

    def rec_one_shot(cmd):
        sent.append(cmd)
        if cmd.startswith("sha256sum %s" % n3_video0.DEVICE_RX):
            return ""                        # force a push, then report the pin after it
        if "base64 -d" in cmd:
            return n3_video0.RECEIVER_SHA256
        if cmd.startswith("getprop init.svc.dji_glasses"):
            return "stopped"
        if cmd.startswith("grep -i"):
            return "   1: 00000000:15C4 ... 0A"
        if cmd.startswith("pgrep"):
            return "123"
        if "getprop init.svc.dji_glasses" in cmd:
            return "running"
        return ""

    class _NullSock:
        def setsockopt(self, *a):
            pass

        def sendall(self, *a):
            pass

        def close(self):
            pass

    # Drive the old path far enough to record its command stream; the stream itself is a no-op.
    try:
        n3_video0.run(log=lambda *_: None, one_shot=rec_one_shot,
                      connector=lambda a: _NullSock(), ffmpeg="ffmpeg",
                      _stop=__import__("threading").Event())
    except Exception:
        pass
    joined = "\n".join(sent)
    # v0.6.3 hallmarks the old path lacks:
    assert n3_screen.ENABLE_ADB_CMD not in joined, "old path should not enable session ADB"
    assert "sys.usb.config none" not in joined
    assert not any(c.startswith("adb forward") for c in sent), "old path has no driverless USB forward"
    # It issued commands over the old channel but never produced the v0.6.3 session-ADB chain.
    assert sent, "the old path should have issued at least one command"


# -- 187-n3-rework enable transcript: the OpenN3Display v0.6.3 USB-direct bring-up --
# The twin above fakes enable_developer_access to a single recorded step. This closes that gap: it
# compares the REAL bring-up (orchestrator/n3_transport.RealN3Device._enable_adb_over_usb) with
# OpenN3Display v0.6.3's enable_adb_session (device.py:725-730, read-only copy at tag v0.6.3). The
# command is matched VERBATIM, including the sys.usb.config toggle: adb over USB (and so a factory
# N3, which offers no RNDIS address) is only reachable by adding `adb` to the gadget, so the faithful
# port runs v0.6.3's own command over the MI_04 control interface. This replaces the earlier
# D2/B-063 divergence, which brought adb up over the stock RNDIS link and never reached a factory N3
# (larynai). A reboot returns either build to stock (sys.usb.config is not persisted).
REF_V063_ENABLE = (
    "sh /data/dji/boot-adb.sh 2>/dev/null || "
    "(/system/bin/adb kill-server 2>/dev/null; setprop service.adb.root 1; "
    "setprop sys.usb.config none; sleep 1; "
    "setprop sys.usb.config rndis,mass_storage,bulk,acm,adb)"
)


def test_enable_command_is_v063_verbatim_including_sys_usb_config():
    """Faithful to v0.6.3: the enable command is theirs, character for character -- the boot-adb.sh
    path and the sys.usb.config fallback that adds `adb` to the USB gadget. There is no RNDIS-free
    way to reach adb over USB without it, so the port runs v0.6.3's own command."""
    assert n3_screen.ENABLE_ADB_CMD == REF_V063_ENABLE
    assert "setprop service.adb.root 1" in n3_screen.ENABLE_ADB_CMD
    assert "sys.usb.config" in n3_screen.ENABLE_ADB_CMD


class _RecLink:
    """A fake MI_04 control link: records the packet written and answers nothing (the enable drops
    USB bulk IN as the gadget rebuilds -- v0.6.3's expected 'Errno 32 Pipe error')."""

    def __init__(self, events):
        self._events = events
        self.written = []

    def write(self, data, timeout_ms=0):
        self.written.append(bytes(data))
        self._events.append("write")

    def read(self, length=65536, timeout_ms=0):
        return b""

    def close(self):
        self._events.append("close")


def test_enable_developer_access_is_the_v063_usb_direct_bringup(monkeypatch):
    """RealN3Device.enable_developer_access does, in order: firmware gate (before any USB activity,
    B-063), one N3 alone on USB, bind WinUSB (never Zadig), open the MI_04 control channel, and send
    v0.6.3's enable command over it via the blackbox RCE handler. No RNDIS host-address step, no nc
    channel, no adb-over-TCP connect. The chain then polls adb for uid=0 over USB."""
    import duml
    import n3_adb
    import n3_firmware
    import n3_onebutton
    import n3_transport

    events = []
    rec = _RecLink(events)
    monkeypatch.setattr(n3_firmware, "gate_refusal", lambda fw: (events.append("gate"), None)[1])
    monkeypatch.setattr(n3_adb, "refuse_usb", lambda *a, **k: (events.append("refuse_usb"), None)[1])
    monkeypatch.setattr(n3_transport.RealN3Device, "bind_winusb",
                        lambda self: (events.append("bind"), (True, ""))[1])
    monkeypatch.setattr(n3_adb, "open_link", lambda log=None: (events.append("open_link"), rec)[1])

    dev = n3_transport.RealN3Device(firmware="01.00.0900", log=lambda *_: None)
    ok, msg = dev.enable_developer_access()
    assert ok, msg

    # Exact ordered transcript: gate -> one-N3 -> bind WinUSB -> open MI_04 -> send enable -> close.
    assert events == ["gate", "refuse_usb", "bind", "open_link", "write", "close"], events
    # The command sent over USB is v0.6.3's, framed with the bare `foo;` RCE prefix (duml.N3_PREFIX).
    assert len(rec.written) == 1
    cmd_bytes = duml.n3_reply_payload(rec.written[0])[4:-1]      # strip [1,2,0,len] head and the 0 tail
    assert cmd_bytes.decode() == duml.N3_PREFIX + ";" + n3_screen.ENABLE_ADB_CMD
    # No RNDIS / nc / adb-over-TCP bring-up anywhere: never a network adbd (service.adb.tcp.port). The
    # one-button start uses USB adb only (n3_onebutton.USB_ADB_ON adds the adb USB function, no tcp port).
    assert b"service.adb.tcp.port" not in rec.written[0] and b"adb.tcp.port" not in rec.written[0]
    assert b"service.adb.tcp.port" not in n3_onebutton.USB_ADB_ON.encode()
    # Idempotent: a second call (the chain's check_adb) issues nothing new.
    before = len(events)
    assert dev.enable_developer_access() == (True, "")
    assert len(events) == before
