"""The N3 adapter on other people's PCs: a phone on adb beside the goggles, and the graphics card that is there."""
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "orchestrator"))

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
        if args[0] == "-t":
            one = [d for d in self.there if d[1] == args[1]]
            if not one:
                return done(1, "", "error: device with transport id '%s' not found\n" % args[1])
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
    assert dev._adb._target() == ["-t", "7"]            # push and forward follow it


def test_goggles_that_came_back_under_another_number_are_found_again():
    dev = device(PHONE, N3)
    dev.shell("id")
    dev._adb.there[1] = (N3[0], "9", N3[2])
    assert dev.shell("id")[0] == 0 and dev._adb._target() == ["-t", "9"]


def test_two_phones_are_never_taken_for_goggles():
    dev = device(PHONE, ("PHONE2", "4", "e3q"))
    assert dev.shell("id")[0] != 0 and all("getprop" in cmd for _who, cmd in dev._adb.ran)


@pytest.mark.parametrize("works, only, want", [
    ({"h264_nvenc", "h264_qsv"}, "", ["d3d11-nvenc"]),
    ({"h264_qsv"}, "", ["qsv-zc"]),
    ({"h264_amf"}, "", ["amf-d3d11"]),                   # was "d3d11-nvenc" up to 1.9.1
    (set(), "", []),
    ({"h264_nvenc"}, "nvenc-cpu", ["nvenc-cpu"]),
    ({"h264_nvenc"}, "amf-d3d11", []),
])
def test_the_encoder_is_one_that_works_here(monkeypatch, works, only, want):
    dev = device(N3)
    monkeypatch.setattr(dev, "find_ffmpeg", lambda: "ffmpeg")
    monkeypatch.setattr(subprocess, "run", lambda cmd, **_k: subprocess.CompletedProcess(
        cmd, 0 if cmd[cmd.index("-c:v") + 1] in works else 1))
    assert dev.detect_encoder(only=only) == want
