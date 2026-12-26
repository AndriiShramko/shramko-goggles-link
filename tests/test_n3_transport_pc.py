"""The N3 adapter on other people's PCs: a phone on adb beside the goggles, and the graphics card that is there."""
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "orchestrator"))

import n3_screen  # noqa: E402
import n3_transport  # noqa: E402

deploy = pytest.importorskip("deploy_goggles3")
PHONE, N3 = ("PHONE1", "3", "panther"), ("0123456789ABCDEF", "7", "e3t_zv300")


class FakeAdb(deploy.Adb):
    """adb.exe with these devices: a command without a target and with two devices runs nothing, as the real one."""

    def __init__(self, *there):
        super().__init__("adb")
        self.there, self.ran = list(there), []

    def _run(self, args, timeout=60, targeted=True):
        def done(rc, out="", err=""):
            return subprocess.CompletedProcess(args, rc, out, err)
        args = (self._target() if targeted else []) + list(args)
        if args[0] == "devices":
            return done(0, "List of devices attached\n" + "".join(
                "%-22s device product:x model:x device:x transport_id:%s\n" % (s, t) for s, t, _p in self.there))
        if args[0] in ("-t", "-s"):         # the words are adb.exe's own
            one = [d for d in self.there if d[args[0] == "-t"] == args[1]]
            if not one:
                return done(1, "", ("error: no device with transport id '%s'\n" if args[0] == "-t"
                                    else "error: device '%s' not found\n") % args[1])
            if len(one) > 1:
                return done(1, "", "error: more than one device with serial '%s'\n" % args[1])
            args = args[2:]
        elif len(self.there) != 1:
            return done(1, "", "error: more than one device/emulator\n" if self.there else "error: no devices/emulators found\n")
        else:
            one = self.there
        self.ran.append((one[0][2], args[-1]))
        return done(0, one[0][2] if "ro.product.device" in args[-1] else "uid=0(root)")


def device(*there):
    dev = n3_transport.RealN3Device(log=lambda *_: None)
    dev._adb = FakeAdb(*there)
    return dev


def test_the_goggles_alone_need_no_search():
    dev = device(N3)
    assert dev.shell("id") == (0, "uid=0(root)") and dev._adb.ran == [("e3t_zv300", "id")] and not dev._adb._target()


def test_with_a_phone_every_command_goes_to_the_goggles():
    dev = device(PHONE, N3)
    assert dev.shell("id") == (0, "uid=0(root)")
    assert dev.shell("setprop dji.glasses_service 0")[0] == 0
    asked = [(who, cmd) for who, cmd in dev._adb.ran if "getprop ro.product.device" not in cmd]
    assert asked == [("e3t_zv300", "id"), ("e3t_zv300", "setprop dji.glasses_service 0")]
    assert dev._adb._target() == ["-s", N3[0]]          # push and forward follow it


def test_goggles_that_come_back_under_another_number_are_found_again():
    dev = device(PHONE, N3)
    dev.shell("id")
    dev._adb.there[1] = (N3[0], "9", N3[2])             # after a USB reset
    assert dev.shell("id")[0] == 0
    dev._adb.there[1] = ("NEWNAME", "9", N3[2])
    assert dev.shell("id")[0] == 0 and dev._adb._target() == ["-s", "NEWNAME"]


@pytest.mark.parametrize("numbers", ["as before", "counted again after a restart of adb"])
def test_goggles_that_went_away_leave_the_phone_alone(numbers):
    dev = device(PHONE, N3)
    dev.shell("id")
    dev._adb.there = [PHONE if numbers == "as before" else (PHONE[0], N3[1], PHONE[2])]
    dev._adb.ran.clear()
    for cmd in ("setprop dji.glasses_service 1", "rm -rf /data/local/tmp/shramko-n3"):
        assert dev.shell(cmd)[0] != 0
    assert all("getprop ro.product.device" in cmd for _who, cmd in dev._adb.ran)      # it was asked its name only


@pytest.mark.parametrize("serial", ["(no serial number)", PHONE[0]])
def test_goggles_without_a_name_of_their_own_on_adb_are_taken_by_number(serial):
    dev = device(PHONE, (serial, "7", N3[2]))
    assert dev.shell("id")[0] == 0 and dev._adb._target() == ["-t", "7"]
    dev._adb.there[1] = (serial, "9", N3[2])
    assert dev.shell("id")[0] == 0 and dev._adb._target() == ["-t", "9"]


@pytest.mark.parametrize("alone, root", [("e3t_zv300", True), ("", True), ("emu64x", False), ("panther", False)])
def test_root_of_an_emulator_is_not_the_root_of_the_goggles(alone, root):
    class Dev(n3_screen.DevicePort):
        def shell(self, cmd, timeout=20.0):
            assert cmd == "id; echo DEV=$(getprop ro.product.device)"
            return 0, "uid=0(root) gid=0(root)\nDEV=%s\n" % alone
    assert n3_screen.N3Screen(Dev(), log=lambda *_: None)._root() is root


def test_the_restore_on_close_goes_to_the_goggles_and_only_after_they_were_changed():
    dev = device(PHONE, N3)
    dev.emergency_restore()
    assert dev._adb.ran == []
    assert dev.before_change() == ""
    dev.emergency_restore()
    who, cmd = dev._adb.ran[-1]
    assert who == N3[2] and cmd.startswith("setprop dji.glasses_service 1; ") and "shramko-n3" in cmd


def test_a_kept_analog_stops_the_start_and_nothing_is_restored():
    dev = device(N3)
    dev.kept = lambda: "Analog is installed"
    assert dev.before_change() == "Analog is installed"
    dev.emergency_restore()
    assert dev._adb.ran == []


def test_two_phones_are_never_taken_for_goggles():
    dev = device(PHONE, ("PHONE2", "4", "e3q"))
    assert dev.shell("id")[0] != 0 and all("getprop" in cmd for _who, cmd in dev._adb.ran)


@pytest.mark.parametrize("cards, screen, only, want", [       # the cards that encode, the ones that can take the screen
    ("nvenc qsv", "nvenc qsv", "", ["d3d11-nvenc"]),
    ("qsv", "qsv", "", ["qsv-zc"]),
    ("qsv", "qsv-sys", "", ["qsv-sys"]),                  # Intel HD 620: zero-copy vpp_qsv fails, system copy works
    ("amf", "amf", "", ["amf-d3d11"]),                   # was "d3d11-nvenc" up to 1.9.1
    ("qsv amf", "amf", "", ["amf-d3d11"]),               # an Intel processor, the screen on the AMD card
    ("qsv", "", "", []),                                 # black-only encoder: never start, the stream would end at 0 frames
    ("", "", "", []),
    ("nvenc", "nvenc", "nvenc-cpu", ["nvenc-cpu"]),
    ("nvenc", "nvenc", "amf-d3d11", []),
    ("qsv", "qsv-sys", "qsv-zc", []),
    ("qsv", "qsv-sys", "qsv-sys", ["qsv-sys"]),
])
def test_the_encoder_is_one_that_works_here(monkeypatch, cards, screen, only, want):
    dev = device(N3)

    def run(cmd, **_k):
        card = cmd[cmd.index("-c:v") + 1].replace("h264_", "")
        assert cmd[-3:] == ["-f", "null", "-"] and "pipe:1" not in cmd and "-frames:v" in cmd    # it ends by itself
        if any("ddagrab" in a for a in cmd):
            if card == "qsv":
                allow = {"qsv-zc", "qsv-sys"} if "qsv" in screen.split() else set(screen.split())
                ok = ("qsv-sys" if "-filter_complex" in cmd else "qsv-zc") in allow
            else:
                ok = card in screen.split()
        else:
            ok = card in cards.split()
        return subprocess.CompletedProcess(cmd, 0 if ok else 1)
    monkeypatch.setattr(dev, "find_ffmpeg", lambda: "ffmpeg")
    monkeypatch.setattr(subprocess, "run", run)
    assert dev.detect_encoder(only=only) == want


def test_a_pc_without_ffmpeg_ends_in_a_failed_check(monkeypatch):
    dev = device(N3)

    def missing():
        raise SystemExit("ffmpeg not found; set SHRAMKO_FFMPEG")
    monkeypatch.setattr(dev, "find_ffmpeg", missing)
    with pytest.raises(RuntimeError, match="ffmpeg not found"):
        dev.detect_encoder()


def test_chosen_qsv_zc_falls_back_to_qsv_sys_on_intel_hd_620(monkeypatch):
    dev = device(N3)
    asked = []

    def detect(only="", first=True):
        asked.append(only)
        return {"qsv-zc": [], "qsv-sys": ["qsv-sys"]}.get(only, [])

    monkeypatch.setattr(dev, "detect_encoder", detect)
    screen = n3_screen.N3Screen(dev, n3_screen.N3ScreenConfig(encoder="qsv-zc"))
    ok, msg = screen.check_encoder()
    assert ok and screen.encoder == "qsv-sys" and asked == ["qsv-zc", "qsv-sys"]


def test_an_unworkable_chosen_encoder_still_stops_before_touching_the_goggles(monkeypatch):
    dev = device(N3)
    monkeypatch.setattr(dev, "detect_encoder", lambda only="", first=True: [])
    screen = n3_screen.N3Screen(dev, n3_screen.N3ScreenConfig(encoder="amf-d3d11"))
    ok, msg = screen.check_encoder()
    assert not ok and "amf-d3d11" in msg and screen.encoder == ""


def test_qsv_sys_scales_sharply_and_keeps_low_delay():
    cmd = n3_screen.build_ffmpeg_cmd("ffmpeg", "qsv-sys")
    graph = cmd[cmd.index("-filter_complex") + 1]
    assert graph == ("ddagrab=output_idx=0:framerate=60:draw_mouse=1:dup_frames=1,"
                     "hwdownload,format=bgra,scale=1920:1080:flags=bicubic"
                     ":out_color_matrix=bt709:out_range=limited,format=nv12,"
                     "setparams=color_primaries=bt709:color_trc=bt709[v]")
    assert cmd[cmd.index("-c:v"):] == [
        "-c:v", "h264_qsv", "-preset", "veryfast", "-async_depth", "1", "-bf", "0",
        "-low_delay_brc", "1", "-look_ahead", "0", "-b:v", "12M", "-maxrate", "12M",
        "-bufsize", "400K", "-g", "120", "-aud", "1",
        "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
        "-an", "-fps_mode", "vfr", "-flush_packets", "1", "-f", "h264", "pipe:1"]
    assert "-fflags" in cmd
