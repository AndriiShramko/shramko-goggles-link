"""B-127 (1.10.1): the PC side of the DJI Goggles N3 picture is OpenN3Display v0.6.3's whole chain.

1.10.0 shipped its receiver and the FFmpeg half of its PC side. FFmpeg 9.1 wants NVENC API 13.1 (driver 610+); GTX 900 and
GTX 10 cards end at driver 58x, so two owners with a GTX 1060 read "No video encoder found" while the picture worked for them
in OpenN3Display, whose own sender comes first. These tests run the PC states we do not own through the real choice and the
real stream loop: an old NVIDIA driver, AMD, Intel, no usable graphics card, a sender that a virus scanner took away, a card
that passes its test and then sends nothing, a cable that drops the link.
"""
import hashlib
import re
import subprocess
import sys
import textwrap
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "orchestrator"))

import n3_encode  # noqa: E402
import n3_screen  # noqa: E402
import n3_transport  # noqa: E402

THEIRS = ROOT / "windows-native" / "openn3display"
SOURCE = THEIRS / "host" / "dxgi-nvenc-sender" / "n3_dxgi_nvenc.cpp"
OLD_DRIVER = b"Driver does not support the required nvenc API version. Required: 13.1 Found: 13.0"


class Pc:
    """subprocess.run of one PC: `sender` works or says why not, `cards` = FFmpeg encoders that open, `takes` = the way
    (mode name) by which the picture of the screen gets through."""

    def __init__(self, sender="", cards=(), takes=()):
        self.sender, self.cards, self.takes, self.ran = sender, cards, takes, []

    def __call__(self, cmd, **kw):
        assert kw["timeout"] <= 12 and kw["stdin"] == subprocess.DEVNULL       # a test never hangs the start
        if "--probe" in cmd:
            self.ran.append("sender")
            return subprocess.CompletedProcess(cmd, 0 if self.sender == "" else 3, b"PROBE_OK nvenc_api=13.0\n",
                                               self.sender.encode())
        assert cmd[-3:] == ["-f", "null", "-"] and "pipe:1" not in cmd and "-frames:v" in cmd    # it ends by itself
        args = " ".join(cmd)
        card = cmd[cmd.index("-c:v") + 1]
        name = {"h264_nvenc": "nvenc", "h264_qsv": "qsv", "libx264": "x264",
                "h264_amf": "amf-lowlatency" if "-usage lowlatency" in args else "amf"}[card]
        if "lavfi" in cmd and "color=" in args:
            self.ran.append("card " + name)
            return subprocess.CompletedProcess(cmd, 0 if name in self.cards else 1, b"", OLD_DRIVER if name == "nvenc" else b"no device")
        way = name + ("/gdi" if "gdigrab" in args else "/copy" if "hwdownload" in args else "")
        self.ran.append("screen " + way)
        return subprocess.CompletedProcess(cmd, 0 if way in self.takes else 1, b"", b"cannot take the screen")


def detect(monkeypatch, pc, **kw):
    monkeypatch.setattr(subprocess, "run", pc)
    monkeypatch.setattr(n3_encode, "sender_path", lambda: "sender.exe")
    return n3_encode.detect(lambda: "ffmpeg", **kw)


def test_a_gtx_1060_with_its_last_driver_gets_openn3displays_sender(monkeypatch):
    pc = Pc(sender="", cards=("x264",), takes=("x264/copy",))        # FFmpeg refuses this driver, their sender does not
    assert detect(monkeypatch, pc) == (["dxgi-nvenc"], {})
    assert pc.ran == ["sender"]                                       # first, as in gpu_probe.detect_best_encoder


def test_negative_control_without_the_sender_the_same_pc_has_no_graphics_encoder(monkeypatch):
    pc = Pc(sender="No NVENCAPIVersion", cards=("x264",), takes=("x264/copy",))
    got, why = detect(monkeypatch, pc)
    assert got == ["x264"]                                            # the picture still comes, from the processor
    assert why["dxgi-nvenc"] == "No NVENCAPIVersion" and "13.1" in why["d3d11-nvenc"]


@pytest.mark.parametrize("cards, takes, want", [
    (("amf", "x264"), ("amf/copy", "x264/copy"), "amf-d3d11"),
    (("amf-lowlatency", "x264"), ("amf-lowlatency/copy", "x264/copy"), "amf-lowlatency"),       # RX 580 refuses ultralowlatency
    (("qsv", "x264"), ("qsv", "x264/copy"), "qsv-zc"),
    (("qsv", "x264"), ("qsv/copy", "x264/copy"), "qsv-sys"),                               # no direct hand-over on this chip
    (("qsv", "x264"), ("qsv/gdi", "x264/copy"), "qsv-sys/gdi"),                            # ddagrab refused
    (("x264",), ("x264/copy",), "x264"),                                                    # no usable graphics card
    (("x264",), ("x264/gdi",), "x264/gdi"),
])
def test_every_kind_of_pc_ends_at_an_encoder_that_works_there(monkeypatch, cards, takes, want):
    got, why = detect(monkeypatch, Pc(sender="No NVIDIA GPU adapter found for NVENC", cards=cards, takes=takes))
    assert got == [want] and "dxgi-nvenc" in why


def test_a_locked_screen_starts_with_the_first_card_that_encodes(monkeypatch):
    assert detect(monkeypatch, Pc(sender="x", cards=("qsv", "x264")))[0] == ["qsv-zc"]


def test_nothing_works_and_the_person_and_the_report_get_every_reason(monkeypatch):
    lines = []
    got, why = detect(monkeypatch, Pc(sender="No NVIDIA GPU adapter found for NVENC"), log=lines.append)
    assert got == [] and set(why) >= {"dxgi-nvenc", "d3d11-nvenc", "qsv-zc", "amf-d3d11", "x264"}
    assert all(any(mode in ln and reason in ln for ln in lines) for mode, reason in why.items())

    class Dev(n3_screen.DevicePort):
        def detect_encoder(self, only="", first=True, skip=()):
            return got

        def encoder_reasons(self):
            return why
    ok, msg = n3_screen.N3Screen(Dev(), n3_screen.N3ScreenConfig(), log=lambda *_: None).check_encoder()
    assert not ok and "Nothing was changed on the goggles" in msg and "Found: 13.0" in msg
    assert "Update your graphics card" not in msg                     # there is no newer driver for these cards


def test_the_chosen_encoder_is_the_only_one_asked(monkeypatch):
    pc = Pc(sender="", cards=("amf",), takes=("amf/copy",))
    assert detect(monkeypatch, pc, only="amf-d3d11")[0] == ["amf-d3d11"] and "sender" not in pc.ran
    pc = Pc(sender="broken", cards=("x264",), takes=("x264/copy",))
    assert detect(monkeypatch, pc, only="dxgi-nvenc")[0] == [] and pc.ran == ["sender"]


def test_another_file_in_place_of_the_sender_is_never_started(monkeypatch, tmp_path):
    import _paths
    fake = tmp_path / "n3_dxgi_nvenc.exe"
    fake.write_bytes(b"MZ not ours")
    ran = []
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: ran.append(a))
    monkeypatch.setattr(_paths, "resource_path", lambda rel: str(fake))
    assert n3_encode.probe_sender() == (False, "the sender is not our build (%s), it is not started"
                                        % hashlib.sha256(fake.read_bytes()).hexdigest()[:12])
    fake.unlink()                                                     # a virus scanner took it away
    ok, why = n3_encode.probe_sender()
    assert not ok and "could not be read" in why and not ran


# ---------------------------------------------------------------------------------------------- the file we ship


def test_the_sender_is_our_build_of_their_unmodified_source():
    exe = THEIRS / "n3_dxgi_nvenc.exe"
    got = hashlib.sha256(exe.read_bytes()).hexdigest()
    assert got == n3_encode.SENDER_SHA256
    assert got in (THEIRS / "SHA256SUMS.txt").read_text(encoding="utf-8")
    assert "%s  windows-native/openn3display/n3_dxgi_nvenc.exe" % got in (
        ROOT / "scripts" / "reviewed-binaries.txt").read_text(encoding="utf-8")
    build = (THEIRS / "build.ps1").read_text(encoding="utf-8").lower()
    for part in (SOURCE, SOURCE.with_name("nvEncodeAPI.h"), SOURCE.with_name("nvenc_api_ver.h"),
                 THEIRS / "device" / "video0-rx" / "v0_link.h"):
        data = part.read_bytes()
        assert any(hashlib.sha256(d).hexdigest() in build for d in (data, data.replace(b"\r\n", b"\n"))), part.name
    assert "GNU GENERAL PUBLIC LICENSE" in (THEIRS / "LICENSE").read_text(encoding="utf-8")


def test_the_installer_carries_the_sender_and_its_source():
    spec = (ROOT / "packaging" / "ShramkoGogglesLink-Setup.spec").read_text(encoding="utf-8")
    assert "(os.path.join(ROOT, 'windows-native', 'openn3display'), 'windows-native/openn3display')" in spec
    assert "'n3_encode'" in spec
    assert n3_encode.SENDER_REL == "windows-native/openn3display/n3_dxgi_nvenc.exe"


@pytest.mark.skipif(sys.platform != "win32", reason="a Windows program")
def test_the_sender_starts_on_this_windows():
    r = subprocess.run([n3_encode.sender_path(), "--version"], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0 and "nvenc_api=13.1, nvenc_min=12.2" in r.stdout, r


def test_the_sender_gets_openn3displays_command_line():
    cfg = n3_screen.N3ScreenConfig(transport="usb-adb", output_idx=1)
    assert n3_encode.sender_cmd("s.exe", cfg) == [            # streamer.build_native_sender_cmd, plug and play defaults
        "s.exe", "--host", "127.0.0.1", "--port", "5572", "--fps", "60", "--max-fps", "60", "--width", "1920",
        "--height", "1080", "--bitrate", "12000000", "--gop", "120", "--reconnect-sec", "10", "--output", "1"]
    known = set(re.findall(r'a == "(--[a-z-]+)"', SOURCE.read_text(encoding="utf-8")))
    assert {a for a in n3_encode.sender_cmd("s.exe", cfg) if a.startswith("--")} <= known


# ---------------------------------------------------------------------------------------------- the stream


class Dev(n3_screen.DevicePort):
    """Goggles whose receiver listens; the PC's sender is a small Python script."""

    def __init__(self, script=None, modes=()):
        self.script, self.modes, self.shells, self.skipped = script, list(modes), [], []

    def find_sender(self):
        return self.script

    def shell(self, cmd, timeout=20.0):
        self.shells.append(cmd)
        if cmd.startswith("id;"):                       # the _receiver_again root guard (review 1.10.1 point 5)
            return 0, "uid=0(root)\nDEV=e3t_zv300\n"
        return 0, {"getprop init.svc.dji_glasses": "stopped", "grep -c 0x1c00 /proc/net/unix 2>/dev/null": "0"}.get(
            cmd, "LISTEN" if cmd.startswith("grep -i") else "")

    def detect_encoder(self, only="", first=True, skip=()):
        self.skipped.append(skip)
        return [m for m in self.modes if m not in skip][:1]

    def encoder_fps(self, encoder, wanted):
        return wanted

    def encoder_reasons(self):
        return {}

    def sleep(self, seconds):
        pass

    def now(self):
        return time.monotonic()


def sender_script(tmp_path, monkeypatch, body):
    path = tmp_path / "sender.py"
    path.write_text("import sys, time\ndef say(t, f=sys.stdout):\n    print(t, file=f, flush=True)\n" + textwrap.dedent(body),
                    encoding="utf-8")
    real = n3_encode.sender_cmd
    monkeypatch.setattr(n3_encode, "sender_cmd", lambda exe, cfg: [sys.executable, "-I", exe] + real(exe, cfg)[1:])
    return str(path)


def test_the_stream_runs_until_stop_and_leaves_no_sender_behind(tmp_path, monkeypatch):
    dev = Dev(sender_script(tmp_path, monkeypatch, """
        say('LINK state=connected')
        n = 0
        while True:
            n += 60
            say('STATS frames=%d idr=1 fps=60.0 mbps=11.9 send_ms=0.4' % n)
            time.sleep(0.05)
        """))
    lines, stop, made = [], threading.Event(), []
    real = subprocess.Popen
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: made.append(real(*a, **k)) or made[-1])

    def log(line):
        lines.append(line)
        if "first picture" in line:
            stop.set()
    screen = n3_screen.N3Screen(dev, n3_screen.N3ScreenConfig(transport="usb-adb"), log=log)
    screen.encoder = "dxgi-nvenc"
    assert screen.stream(_stop=stop) >= 60
    assert made and made[0].poll() is not None and not dev.skipped                 # ended, and no other encoder was tried


def test_an_encoder_that_sends_nothing_hands_over_and_the_receiver_is_started_anew(tmp_path, monkeypatch):
    dev = Dev(sender_script(tmp_path, monkeypatch, """
        say('CreateBitstreamBuffer failed: 8', sys.stderr)
        sys.exit(4)
        """), modes=("dxgi-nvenc", "nvenc-cpu", "x264"))
    lines, sent = [], []
    screen = n3_screen.N3Screen(dev, n3_screen.N3ScreenConfig(transport="usb-adb"), log=lines.append)
    monkeypatch.setattr(screen, "_stream_ffmpeg", lambda encoder, stop: sent.append(encoder) or (0 if encoder == "nvenc-cpu" else 900))
    screen.encoder = "dxgi-nvenc"
    assert screen.stream() == 900 and sent == ["nvenc-cpu", "x264"]
    assert dev.skipped == [("dxgi-nvenc",), ("dxgi-nvenc", "nvenc-cpu")]
    assert sum(c.startswith("nohup ") for c in dev.shells) == 2
    assert any("CreateBitstreamBuffer failed: 8" in ln for ln in lines)            # the reason reaches the report


def test_a_receiver_that_keeps_closing_the_link_ends_the_stream(tmp_path, monkeypatch):
    dev = Dev(sender_script(tmp_path, monkeypatch, """
        while True:
            say('LINK state=connected')
            say('STATS frames=1 idr=1 fps=1.0 mbps=0.1 send_ms=0.1')
            say('LINK state=lost', sys.stderr)
            time.sleep(0.02)
        """))
    lines = []
    screen = n3_screen.N3Screen(dev, n3_screen.N3ScreenConfig(transport="usb-adb"), log=lines.append)
    screen.encoder = "dxgi-nvenc"
    began = time.monotonic()
    screen.stream()
    assert time.monotonic() - began < 20 and any("keeps closing the connection" in ln for ln in lines)


# ---------------------------------------------------------------------------------------------- the monitor


LAPTOP = {"monitors": [                                                # the panel on Intel, the big screen on NVIDIA
    {"index": 0, "name": "\\\\.\\DISPLAY1", "width": 1920, "height": 1080, "adapter": "Intel", "primary": False, "ddagrab_output_idx": 0},
    {"index": 1, "name": "\\\\.\\DISPLAY5", "width": 2560, "height": 1440, "adapter": "NVIDIA", "primary": True, "ddagrab_output_idx": 0},
    {"index": 2, "name": "\\\\.\\DISPLAY6", "width": 1920, "height": 1080, "adapter": "NVIDIA", "primary": False, "ddagrab_output_idx": 1}]}


@pytest.mark.parametrize("text, want", [
    (None, (1, 0)), ("0", (0, 0)), ("2", (2, 1)), ("display6", (2, 1)), ("\\\\.\\DISPLAY5", (1, 0)), ("9", (0, None))])
def test_the_monitor_of_the_session(text, want):
    cfg = n3_screen.N3ScreenConfig()
    n3_transport.choose_monitor(cfg, text, log=lambda *_: None, analyse=lambda: LAPTOP)
    assert (cfg.output_idx, cfg.dda_output_idx) == want


def test_an_unreadable_monitor_list_does_not_stop_the_start():
    cfg = n3_screen.N3ScreenConfig()
    n3_transport.choose_monitor(cfg, "1", log=lambda *_: None, analyse=lambda: 1 / 0)
    assert (cfg.output_idx, cfg.dda_output_idx) == (0, None)


# ---------------------------------------------------------------------------------------------- the report


def test_a_report_of_an_n3_session_names_the_pc_and_the_reasons(tmp_path):
    import feedback
    log = tmp_path / "run-20261226-140000.log"
    log.write_text("Windows: Windows 10 Pro 22H2\nProcessor: AMD64 (12 logical cores)\nGraphics: NVIDIA GeForce GTX 1060 6GB\n"
                   "[n3] encoder test: dxgi-nvenc does not work here: no answer within 8 s\n", encoding="utf-8")
    got = feedback.collect(log, "error", release="1.10.1").groups
    assert [ln.split(":")[0] for ln in got[2]["pc"]["lines"]] == ["Windows", "Processor", "Graphics"]
    assert any("no answer within 8 s" in ln for ln in got[1]["runLog"])
