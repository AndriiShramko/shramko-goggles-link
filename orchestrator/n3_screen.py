# SPDX-License-Identifier: AGPL-3.0-or-later
"""Lane 187-n3-whole: the DJI Goggles N3 PC screen, taken whole from OpenN3Display v0.6.3.

This is a faithful port of OpenN3Display's PC-screen chain, step for step, in the same
order with the same waits and checks (nitinbngowda/OpenN3Display, a5dc3e0, tag v0.6.3,
GPL-3.0-or-later; https://github.com/nitinbngowda/OpenN3Display). It supersedes the
train-181 DUML/nc-on-RNDIS path, which ran a receiver from their v0.4.2 over a
stock-RNDIS command listener and needed the host address step that stopped users
without Administrator (B-047, issue #441).

What is the same as v0.6.3 (src/openn3display/{stream_checks,device,streamer}.py):
  * run_checks, in order: usb, adb, compat, analog, encoder, network -> switch.
  * enable_adb_session: the MI_04 USB RCE trigger toggles sys.usb.config to add `adb`.
  * sync the receiver (push + SHA-256 before push and on the device), stop any old one.
  * stop_stock_ui: setprop dji.glasses_service 0, poll init.svc.dji_glasses==stopped and
    0x1c00==0, escalate a dji_services pkill after 2.5 s, sleep 1, clear lock/arm.
  * launch n3_video0_rx --port 5572 --width W --height H --nframes 8 --max-queued 3 [--hud].
  * wait for the receiver to LISTEN on TCP 5572; exit-before-LISTEN check.
  * usb-adb (default): adb forward tcp:5572 tcp:5572, stream to 127.0.0.1 (no IP, no admin).
  * stream: FFmpeg low-latency -> Annex-B AU split -> [u32 LE len][AU] over TCP, TCP_NODELAY.
  * restore_stock_ui: SIGKILL the receiver, setprop dji.glasses_service 1, verify running.

What differs, and why (docs/wip/187-n3-whole.md):
  * D1 default transport = usb-adb (theirs defaults rndis-tcp; their SETUP/CLI call usb-adb
    "Plug and play", no static IP, no admin). rndis-tcp stays only as a fallback.
  * D3 receiver folder is our /data/local/tmp/shramko-n3, not their odji, and the receiver is
    killed by its full path, so a separately installed OpenN3Display is never touched
    (lead decision 4, review 39). Same bytes, chmod, SHA-256 gate; only the path differs.
  * stop_stock_ui / restore_stock_ui use the plain branch of theirs: we install no
    Settings>Analog menu, so the menu-helper/supervisor signalling and _start_menu_ui are
    omitted (touching a user's OpenN3Display menu is forbidden, D3).
  * after their encoders come steps of ours for PCs where none of theirs gives a picture, the
    processor last (orchestrator/n3_encode.py).

Up to 1.10.0 their own sender (n3_dxgi_nvenc.exe, the first encoder of their list) was left out here
with the note "latency only". It was not: it is the only NVIDIA encoder of theirs that works with the
last driver of GTX 900 and GTX 10 cards, and their owners got no picture (B-127). It is built from
their source by our CI: windows-native/openn3display/.

The AU framing and FFmpeg command line are ported verbatim from OpenN3Display streamer.py.
Co-authored-by: nitinbngowda <noreply@github.com>

Every device call and every socket goes through an injected port, so the whole chain runs
against a fake N3 in tests (tests/test_n3_screen_twin.py) with no goggles, adb or network.
"""
from __future__ import annotations

import hashlib
import os
import re
import socket
import struct
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from typing import Callable, Optional

# --- constants (OpenN3Display v0.6.3 config.py / device.py) -------------------
# analog.py MENU_IDLE_CHECK, verbatim. Read-only. Not `pgrep -x`: a process name is cut to 15 characters on the
# goggles and the daemons of the menu are called odji_..., so that question never saw a running Analog.
ANALOG_IDLE_CHECK = (
    "cd /data/local/tmp/odji 2>/dev/null; busy=0; "
    "pgrep -f '[n]3_analog_disp|[s]2_sdr_daemon|[n]3_avc' >/dev/null && busy=1; "
    "[ -e analog-on ] && busy=1; "
    "for f in disp.pid sdr_daemon.pid; do p=$(cat $f 2>/dev/null); "
    '[ -n "$p" ] && [ -d "/proc/$p" ] && busy=1; done; '
    "if [ -f analog.status ]; then "
    "a=$(( $(date +%s) - $(stat -c %Y analog.status 2>/dev/null || echo 0) )); "
    '[ "$a" -lt 10 ] && busy=1; fi; '
    '[ "$busy" = 0 ] && echo IDLE'
)
FW_VERSION = re.compile(r"(\d{2}\.\d{2}\.\d{2})\.?(\d{2})(?!\d)")      # compat.py: XX.XX.XXXX or XX.XX.XX.XX

VIDEO_PORT = 5572
DEFAULT_WIDTH = 1920
DEFAULT_HEIGHT = 1080
DEFAULT_FPS = 60
DEFAULT_BITRATE = "20M"
DEFAULT_BUFSIZE = "2M"            # 400K was too tight (macroblocks/smearing on motion); 2M keeps low delay
DEFAULT_GOP = 60                  # keyframe every 1 s so motion artifacts clear quickly
NFRAMES = 8
MAX_QUEUED = 3
LISTEN_TIMEOUT_S = 60             # v0.6.3 listen_timeout_sec
STOP_UI_TIMEOUT_S = 15.0
RESTORE_TIMEOUT_S = 30.0

RNDIS_HOST = "192.168.60.2"       # the goggles over stock RNDIS (rndis-tcp fallback)
RNDIS_HOST_IP = "192.168.60.1"    # the PC's address on that subnet
SENDER = "dxgi-nvenc"             # n3_dxgi_nvenc.exe, OpenN3Display's own sender: first in their order
SUPPORTED_ENCODERS = (SENDER, "d3d11-nvenc", "nvenc-cpu", "qsv-zc", "qsv-sys", "amf-d3d11", "amf-lowlatency", "x264")
RECONNECT_S = 10.0                # v0.6.3 reconnect_sec: the sender reconnects for that long after a link drop
RECONNECTS_MAX = 12               # this many reconnects within RECONNECTS_IN_S: the receiver is gone (adb still answers)
RECONNECTS_IN_S = 20.0
X264_BUFSIZE = "1500K"            # one slice of 187 KB at most, far under the receiver's 1 MiB a picture
# When a chosen encoder can encode a synthetic frame but cannot take the desktop (ddagrab/vpp_qsv
# on Intel HD Graphics 620, for instance), try this fallback before refusing the start.
ENCODER_FALLBACKS = {"qsv-zc": ("qsv-sys",)}
# Colour (#199): swscale's default for RGB is BT.601 while the goggles decode BT.709; that mismatch
# turns dark green grey. Same conversion, frame tags and stream tags as eyepiece_pc's copy chain.
SWS_BT709 = ':out_color_matrix=bt709:out_range=limited'
FRAME_BT709 = ',setparams=color_primaries=bt709:color_trc=bt709'
BT709_TAGS = ['-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709']

# D3: our own folder, not OpenN3Display's odji. Flat file under /data/local/tmp.
DEVICE_SCRATCH = "/data/local/tmp/shramko-n3"
DEVICE_RX = DEVICE_SCRATCH + "/n3_video0_rx"
DEVICE_LOG = DEVICE_SCRATCH + "/v0.log"

# ensure_scratch (v0.6.3 device.py ensure_scratch + _UNLOCK_SCRATCH): on a fresh N3 that never ran
# OpenN3Display, /data/local/tmp can carry Android's usual label shell_data_file, which gives root over
# ADB (u:r:su:s0) no rights there -- even mkdir is "Permission denied" as root and su cannot relabel it.
# dji_services can relabel it to system_data_file, the label of the rest of /data; no DJI program loses
# access by that (docs/AGENT_KT.md, "SELinux Domains on N3"). The relabel touches only the /data/local/tmp
# node itself and our own folder, never OpenN3Display's odji (D3, hard rule: never touch a user's menu/files).
UNLOCK_SCRATCH = (
    "cd /data/local/tmp && L=u:object_r:system_data_file:s0 && chcon -h $L . && "
    "{ chcon -hR $L shramko-n3 2>/dev/null; true; }"
)

# OpenN3Display's own Settings > Analog menu session, detected read-only BEFORE anything on the goggles is
# changed. When a menu session is up, init thinks dji_glasses is stopped yet a UI still holds the 0x1c00
# mailbox -- the menu supervisor's own dji_glasses instance, which init does not track (v0.6.3 device.py
# _menu_ui_is_up / MENU_UI_SH). /vendor/mod_n3_menu.so present = the menu is OpenN3Display's. Our stop of
# the DJI screen cannot see that instance, so it must never run: we refuse here and leave the menu alone.
MENU_UP_CHECK = (
    "m=0; [ -e /vendor/mod_n3_menu.so ] && "
    '[ "$(getprop init.svc.dji_glasses)" = stopped ] && '
    '[ "$(grep -c 0x1c00 /proc/net/unix 2>/dev/null)" = 1 ] && m=1; echo MENU=$m'
)
# The way to leave Analog is OpenN3Display's own (README v0.6.3: "holding Back for 1.2 s leaves Analog"); the
# PC screen and Analog never run together (README/SAFETY: a PC session is refused while a menu session owns
# the radio), so the only safe path is to ask the person to leave the menu -- never to stop or change it.
MENU_REFUSAL_TEXT = ("OpenN3Display's Analog menu is open on the goggles (Settings > Analog). The PC screen "
                     "and Analog cannot run at the same time, and this never changes your Analog menu. On the "
                     "goggles, hold the Back button for about 1.2 seconds to leave Analog, then press Start again.")
# Match our receiver by its folder path (D3: never a bare name, so a separately installed
# OpenN3Display in its own folder is untouched). For pgrep the first letter is bracketed so the
# pattern does not match the command line of the shell that asks.
RX_PGREP = "[s]hramko-n3/n3_video0_rx"
RX_PKILL = RX_PGREP                 # bracketed as well: `pkill -f` would end the shell that runs it

# enable_adb_session, verbatim from v0.6.3 device.py (DEVICE_BOOT_ADB is theirs).
DEVICE_BOOT_ADB = "/data/dji/boot-adb.sh"
ENABLE_ADB_CMD = (
    f"sh {DEVICE_BOOT_ADB} 2>/dev/null || "
    "(/system/bin/adb kill-server 2>/dev/null; setprop service.adb.root 1; "
    "setprop sys.usb.config none; sleep 1; "
    "setprop sys.usb.config rndis,mass_storage,bulk,acm,adb)"
)

# stream_checks.CHECKS (key, title), in the order they run. "switch" is the start itself.
CHECKS = (
    ("usb", "Goggles connected"),
    ("adb", "Developer access (ADB) is on"),
    ("compat", "Right goggles and firmware"),
    ("analog", "Analog is off"),
    ("encoder", "Graphics card can encode"),
    ("network", "Connection answers"),
    ("switch", "Switch the goggles to your PC"),
)


NO_ENCODER_TEXT = ("This PC could not turn its screen into video, neither with the graphics card nor with the processor. "
                   "Nothing was changed on the goggles. Press Report a problem: the report says why.")


def say(text: str) -> None:
    print(text, flush=True)


# --- H.264 Annex-B access-unit framing (OpenN3Display streamer.py, verbatim) --

AUD = b"\x00\x00\x00\x01\x09"
MAX_PENDING_BUF_BYTES = 4 * 1024 * 1024


def analyze_au(au: bytes) -> tuple[int, int]:
    """(primary_nal_type, is_idr) by scanning Annex-B start codes. OpenN3Display."""
    first_non_aud = -1
    is_idr = 0
    i = 0
    n = len(au)
    while i + 3 < n:
        if i + 4 < n and au[i:i + 4] == b"\x00\x00\x00\x01":
            t = au[i + 4] & 0x1F
            i += 4
        elif au[i:i + 3] == b"\x00\x00\x01":
            t = au[i + 3] & 0x1F
            i += 3
        else:
            i += 1
            continue
        if t == 5:
            is_idr = 1
        if first_non_aud == -1 and t not in (9, 6):
            first_non_aud = t
        if 1 <= t <= 5:
            return (5 if is_idr else t), is_idr
    return first_non_aud, is_idr


def split_aus(buf: bytearray, flush: bool = False) -> list[bytes]:
    """Extract complete AUD-delimited access units in place from `buf`. OpenN3Display."""
    aus: list[bytes] = []
    p0 = buf.find(AUD)
    if p0 < 0:
        if flush:
            buf.clear()
        elif len(buf) > len(AUD) - 1:
            del buf[:-(len(AUD) - 1)]
        return aus
    while True:
        p1 = buf.find(AUD, p0 + 5)
        if p1 < 0:
            break
        aus.append(bytes(buf[p0:p1]))
        p0 = p1
    if flush:
        if len(buf) > p0 + 5:
            aus.append(bytes(buf[p0:]))
        buf.clear()
    elif p0 > 0:
        del buf[:p0]
    if not flush and len(buf) > MAX_PENDING_BUF_BYTES:
        del buf[:-(len(AUD) - 1)]
    return aus


def frame_au(au: bytes) -> bytes:
    """One access unit on the wire: [u32 LE length][Annex-B AU]. OpenN3Display."""
    return struct.pack("<I", len(au)) + au


def build_ffmpeg_cmd(ffmpeg, encoder="d3d11-nvenc", width=DEFAULT_WIDTH, height=DEFAULT_HEIGHT,
                     fps=DEFAULT_FPS, bitrate=DEFAULT_BITRATE, bufsize=DEFAULT_BUFSIZE,
                     gop=DEFAULT_GOP, output_idx=0, dup_frames=True, dda_device_args=()):
    """OpenN3Display v0.6.3 streamer.build_ffmpeg_cmd, verbatim settings (no train-181
    qsv extras, bufsize 400K). GPL-3.0-or-later. Ours: "qsv-sys", "amf-lowlatency", "x264" and a
    name with "/gdi" (the screen taken with gdigrab), see n3_encode.py."""
    encoder, _, gdi = encoder.partition("/")
    dup = 1 if dup_frames else 0
    common_in = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin",
                 "-fflags", "+nobuffer+flush_packets", "-flags", "low_delay",
                 "-max_delay", "0"]
    nvenc_args = ["-c:v", "h264_nvenc", "-preset", "p1", "-tune", "ull", "-zerolatency", "1",
                  "-delay", "0", "-bf", "0", "-rc", "cbr", "-b:v", bitrate, "-maxrate", bitrate,
                  "-bufsize", bufsize, "-g", str(gop), "-aud", "1"]
    qsv_args = ["-c:v", "h264_qsv", "-preset", "veryfast", "-async_depth", "1", "-bf", "0",
                "-low_delay_brc", "1", "-look_ahead", "0", "-b:v", bitrate, "-maxrate", bitrate,
                "-bufsize", bufsize, "-g", str(gop), "-aud", "1"]
    amf_args = ["-c:v", "h264_amf", "-usage", "ultralowlatency", "-quality", "speed", "-rc", "cbr",
                "-b:v", bitrate, "-maxrate", bitrate, "-bufsize", bufsize, "-g", str(gop), "-aud", "1"]
    common_out = ["-an", "-fps_mode", "vfr", "-flush_packets", "1", "-f", "h264", "pipe:1"]
    amf_low_args = [*amf_args[:3], "lowlatency", *amf_args[4:], "-bf", "0"]
    x264_args = ["-c:v", "libx264", "-preset", "ultrafast", "-tune", "zerolatency", "-profile:v", "high",
                 "-b:v", bitrate, "-maxrate", bitrate, "-bufsize", X264_BUFSIZE, "-bf", "0", "-refs", "1",
                 "-g", str(gop), "-forced-idr", "1", "-colorspace", "bt709", "-color_primaries", "bt709",
                 "-color_trc", "bt709", "-color_range", "tv",
                 "-x264-params", "aud=1:repeat-headers=1:scenecut=0:threads=1:8x8dct=1"]
    size = "scale=%d:%d:flags=fast_bilinear" % (width, height)
    if gdi:
        own = {"nvenc-cpu": (size, "yuv420p", nvenc_args), "qsv-sys": (size, "nv12", qsv_args),
               "amf-d3d11": (size, "nv12", amf_args), "amf-lowlatency": (size, "nv12", amf_low_args),
               "x264": (size + ":out_color_matrix=bt709:out_range=tv", "yuv420p", x264_args)}
        if gdi != "gdi" or encoder not in own:
            raise ValueError("unsupported encoder %r" % "/".join((encoder, gdi)))
        scale, pix, args = own[encoder]
        return [*common_in, "-f", "gdigrab", "-framerate", str(fps), "-draw_mouse", "1", "-i", "desktop",
                "-vf", scale, "-pix_fmt", pix, *args, *common_out]
    grab = "ddagrab=output_idx=%d:framerate=%d:draw_mouse=1:dup_frames=%d" % (output_idx, fps, dup)
    if dda_device_args:
        # The monitor is on a second graphics card (DXGI adapter != 0). With `-f lavfi -i ddagrab=...`
        # ffmpeg ignores the filter's D3D11 device and always grabs adapter 0 (eyepiece-pc/autotune.py,
        # "monitor choice"); the adapter is chosen only with `-init_hw_device d3d11va=dda:N -filter_hw_device
        # dda` in a -filter_complex graph, and output_idx is then the DXGI output index on that adapter. This
        # mirrors eyepiece_pc.encoder_command, which already streams the Goggles-3/bridge path from any card.
        graphs = {
            "d3d11-nvenc": ("%s,hwdownload,format=bgra,hwupload_cuda,scale_cuda=%d:%d:format=nv12"
                            % (grab, width, height), nvenc_args),
            "nvenc-cpu": ("%s,hwdownload,format=bgra,scale=%d:%d,format=yuv420p" % (grab, width, height), nvenc_args),
            "qsv-zc": ("%s,hwmap=derive_device=qsv:extra_hw_frames=16,vpp_qsv=w=%d:h=%d:format=nv12"
                       % (grab, width, height), qsv_args),
            "qsv-sys": ("%s,hwdownload,format=bgra,%s,format=nv12" % (grab, size), qsv_args),
            "amf-d3d11": ("%s,hwdownload,format=bgra,scale=%d:%d,format=nv12" % (grab, width, height), amf_args),
            "amf-lowlatency": ("%s,hwdownload,format=bgra,%s,format=nv12" % (grab, size), amf_low_args),
            "x264": ("%s,hwdownload,format=bgra,%s:out_color_matrix=bt709:out_range=tv,format=yuv420p"
                     % (grab, size), x264_args),
        }
        if encoder not in graphs:
            raise ValueError("unsupported encoder %r" % encoder)
        graph, enc_args = graphs[encoder]
        # Input-format flags (-fflags...) belong to an -i input; a source-filter graph has none, so drop them
        # the way the qsv-sys -filter_complex branch below does.
        return [*common_in[:common_in.index("-fflags")], *dda_device_args, "-filter_complex", graph + "[v]",
                "-map", "[v]", *enc_args, *common_out]
    if encoder == "amf-lowlatency":
        return [*common_in, "-f", "lavfi", "-i", "%s,hwdownload,format=bgra,%s,format=nv12" % (grab, size),
                *amf_low_args, *common_out]
    if encoder == "x264":
        return [*common_in, "-f", "lavfi", "-i",
                "%s,hwdownload,format=bgra,%s:out_color_matrix=bt709:out_range=tv,format=yuv420p" % (grab, size),
                *x264_args, *common_out]
    if encoder == "d3d11-nvenc":
        return [*common_in, "-f", "lavfi", "-i", "%s,hwdownload,format=bgra" % grab,
                "-vf", "hwupload_cuda,scale_cuda=%d:%d:format=nv12" % (width, height),
                *nvenc_args, *common_out]
    if encoder == "nvenc-cpu":
        return [*common_in, "-f", "lavfi", "-i",
                "%s,hwdownload,format=bgra,scale=%d:%d" % (grab, width, height),
                "-pix_fmt", "yuv420p", *nvenc_args, *common_out]
    if encoder == "qsv-zc":
        return [*common_in, "-f", "lavfi", "-i",
                ("%s,hwmap=derive_device=qsv:extra_hw_frames=16,"
                 "vpp_qsv=w=%d:h=%d:format=nv12" % (grab, width, height)),
                *qsv_args, *common_out]
    if encoder == "qsv-sys":
        # Zero-copy ddagrab -> vpp_qsv fails on some Intel iGPUs (HD 620); downloading the
        # frame to system memory, scaling, and uploading to QSV works and still encodes on the GPU.
        # bicubic keeps the text sharp (+9.6 dB PSNR over fast_bilinear) without the multi-second
        # stalls that lanczos caused when Windows opened a heavy window (Settings). BT.709 (#199).
        return [*common_in[:common_in.index("-fflags")], "-filter_complex",
                "%s,hwdownload,format=bgra,scale=%d:%d:flags=bicubic%s,format=nv12%s[v]"
                % (grab, width, height, SWS_BT709, FRAME_BT709),
                "-map", "[v]", *qsv_args, *BT709_TAGS, *common_out]
    if encoder == "amf-d3d11":
        return [*common_in, "-f", "lavfi", "-i",
                "%s,hwdownload,format=bgra,scale=%d:%d" % (grab, width, height),
                "-pix_fmt", "nv12", *amf_args, *common_out]
    raise ValueError("unsupported encoder %r" % encoder)


# --- config -------------------------------------------------------------------

@dataclass
class N3ScreenConfig:
    transport: str = "usb-adb"          # D1: default; "rndis-tcp" is the fallback
    port: int = VIDEO_PORT
    width: int = DEFAULT_WIDTH
    height: int = DEFAULT_HEIGHT
    fps: int = DEFAULT_FPS
    bitrate: str = DEFAULT_BITRATE
    bufsize: str = DEFAULT_BUFSIZE
    gop: int = DEFAULT_GOP
    encoder: str = "auto"
    show_hud: bool = True
    auto_enable_adb: bool = True
    listen_timeout_s: float = LISTEN_TIMEOUT_S
    reconnect_s: float = RECONNECT_S
    output_idx: int = 0                 # the monitor, counted over all graphics cards (config.py output_idx)
    dda_output_idx: Optional[int] = None    # the same monitor in FFmpeg's count (per card); None = output_idx
    dda_device_args: tuple = ()         # ffmpeg -init_hw_device args to pick the monitor's graphics card; () = card 0

    def effective_host(self) -> str:
        """127.0.0.1 for driverless USB ADB forward, else the RNDIS host."""
        return "127.0.0.1" if self.transport == "usb-adb" else RNDIS_HOST


# --- the device port: every goggles-facing call the chain makes ---------------
# The real adapter wires these to winpnp/goggles_usb/adb.exe; the twin records them.

class DevicePort:
    """Named steps the chain calls. A real adapter talks to the goggles; the twin fakes it.

    shell(cmd) -> (rc, out) runs one root shell command on the goggles (over session ADB).
    adb_forward / adb_remove_forward set up the driverless USB TCP forward.
    ping_host(host) -> bool is the rndis-tcp reachability check.
    All waits go through sleep() so the twin can use a fake clock.
    """

    def shell(self, cmd: str, timeout: float = 20.0) -> tuple[int, str]:
        """One root shell command over session ADB. Only valid once developer access is on."""
        raise NotImplementedError

    def run_in_dji_services(self, cmd: str) -> tuple[int, str]:
        """Run one command in the goggles' dji_services context over the USB control path, for the one step
        root ADB cannot do: relabel /data/local/tmp when a fresh N3's SELinux label blocks even mkdir
        (v0.6.3 device.py run_in_dji_services). (rc, err); rc 0 = the command was delivered."""
        raise NotImplementedError

    def enable_developer_access(self) -> tuple[bool, str]:
        """Turn developer access (root ADB) on for this session over the USB control path.

        This is the one step our program does differently from OpenN3Display's bundled
        helper (D2): the real adapter drives it through our own USB control layer, not an
        adb shell (adb is not up yet). A reboot always returns the goggles to stock.
        """
        raise NotImplementedError

    def adb_forward(self, local_port: int, remote_port: int) -> tuple[bool, str]:
        raise NotImplementedError

    def adb_remove_forward(self, local_port: int) -> None:
        raise NotImplementedError

    def ping_host(self, host: str) -> bool:
        raise NotImplementedError

    def usb_state(self) -> str:
        """'ready' | 'needs_driver' | 'no_interface' | 'absent' | 'unknown' (usb_state.py)."""
        raise NotImplementedError

    def bind_winusb(self) -> tuple[bool, str]:
        """Bind WinUSB on MI_04 ourselves (D4). (ok, message)."""
        raise NotImplementedError

    def detect_encoder(self, only: str = "", first: bool = True, skip: tuple = ()) -> list[str]:
        """Encoder modes that work on this PC, best first (gpu_probe.detect_best_encoder)."""
        raise NotImplementedError

    def encoder_reasons(self) -> dict:
        """After detect_encoder: why each mode it tried does not work here."""
        return {}

    def encoder_fps(self, encoder: str, wanted: int) -> int:
        """The rate this encoder keeps up with on this PC."""
        return wanted

    def find_sender(self) -> str:
        """The path of our build of n3_dxgi_nvenc.exe, its SHA-256 checked."""
        raise RuntimeError("no sender here")

    def before_change(self) -> str:
        """Asked once, after every check and before the first change on the goggles. A text = do not start."""
        return ""

    def receiver_bytes(self) -> bytes:
        """The bundled v0.6.3 n3_video0_rx bytes to push."""
        raise NotImplementedError

    def push_file(self, local_bytes: bytes, remote_path: str) -> tuple[bool, str]:
        """adb push of the receiver to the goggles."""
        raise NotImplementedError

    def ensure_host_ip(self) -> str:
        """rndis-tcp only: hand the PC a 192.168.60.x address (DHCP wait, then one prompt)."""
        raise NotImplementedError

    def connect_stream(self, host: str, port: int):
        """Open the TCP socket to the receiver (socket.create_connection)."""
        raise NotImplementedError

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)

    def now(self) -> float:
        return time.monotonic()

    def find_ffmpeg(self) -> str:
        raise NotImplementedError


# --- the chain ----------------------------------------------------------------

class N3Screen:
    """OpenN3Display v0.6.3's PC-screen chain, driven through a DevicePort."""

    def __init__(self, dev: DevicePort, cfg: Optional[N3ScreenConfig] = None, log: Callable[[str], None] = say):
        self.dev = dev
        self.cfg = cfg or N3ScreenConfig()
        self.log = log
        self.encoder = ""   # the working encoder the checks found

    # ---- checks (stream_checks.py), in order, stop at the first that fails ----

    def check_usb(self) -> tuple[bool, str]:
        if self._root():
            return True, ""          # ADB answers, so cable, goggles and driver are fine (stream_checks.check_usb)
        state = self.dev.usb_state()
        if state == "ready":
            return True, ""
        if state == "needs_driver":
            ok, msg = self.dev.bind_winusb()       # D4: we bind WinUSB, never Zadig/admin
            return (True, "") if ok else (False, msg)
        if state == "absent":
            return False, "The goggles aren't plugged in, or aren't switched on yet."
        if state == "no_interface":
            return False, "Turn off OTG Wired Connection on the goggles, in Settings > About."
        return True, ""  # 'unknown': let ADB decide

    def check_adb(self) -> tuple[bool, str]:
        if self.cfg.auto_enable_adb:
            return self.enable_adb_session()
        rc, _ = self.dev.shell("id", timeout=2.0)
        return (True, "") if rc == 0 else (False, "ADB is off on the goggles.")

    def check_compat(self) -> tuple[bool, str]:
        # Device id + firmware verified over the open session before the first display change
        # (coord pt 3). The launcher already refused off-list firmware before any USB activity
        # (n3_firmware.gate_refusal); this re-reads the live firmware and refuses if it is not a
        # confirmed-picture one, so the chain never stops the DJI screen on the wrong firmware.
        import n3_firmware
        rc, out = self.dev.shell(
            "echo DEV=$(getprop ro.product.device); "
            "echo FW0=$(getprop dji.prop.external_version); "
            "echo FW1=$(getprop ro.dji.version); "
            "echo FW2=$(getprop ro.build.display.id); "
            "echo FW3=$(getprop ro.build.version.incremental); "
            "echo FW4=$(cat /etc/dji_version 2>/dev/null | head -n 1)",
            timeout=6.0)
        if rc != 0:
            return False, "Could not read the goggles' identity."
        # OpenN3Display compat.py: five answers, each on its own line, the first one that carries a version counts.
        # B-125: 1.8.7 to 1.9.1 asked for the version and the build as one string and took "01.00.09.00" + "29024"
        # for an unknown firmware, so every real N3 on 01.00.0900 was refused.
        said = dict(line.strip().split("=", 1) for line in out.splitlines() if "=" in line)
        dev_id = said.get("DEV", "").strip()
        found = [FW_VERSION.search(said.get("FW%d" % i, "")) for i in range(5)]
        fw = next(("%s%s" % m.groups() for m in found if m), "")
        if not dev_id:
            return False, "The goggles did not say which model they are. Press Start again."
        if "zv300" not in dev_id:
            return False, "These are not DJI Goggles N3 (%s)." % dev_id
        key = n3_firmware.canonical(fw)
        if fw and not n3_firmware.is_allowed(fw):
            # Name the firmware that works and the way to it; never "not supported".
            return False, ("This N3 runs firmware %s. The PC screen is confirmed on DJI Goggles N3 "
                           "firmware 01.00.0900; the firmware help page shows the way to it." % (key or fw))
        return True, (key or fw)

    def check_analog(self) -> tuple[bool, str]:
        """stream_checks.py: off once nothing runs and its status file stops changing (it stays fresh for 10 s after
        a stop, so that long we ask again; a file that changes meanwhile means a live session).

        First, read-only and before anything on the goggles is changed, refuse if OpenN3Display's own Settings >
        Analog menu session is up (D3 hard rule: we never stop, change or delete it). That session is not caught
        by the idle check below -- an open menu that is not receiving runs none of its analog daemons -- so our
        stop of the DJI screen could not see it and would start our picture over a living menu."""
        rc, out = self.dev.shell(MENU_UP_CHECK, timeout=6.0)
        if rc == 0 and "MENU=1" in out:
            return False, MENU_REFUSAL_TEXT
        cmd = "(%s); echo AT=$(stat -c %%Y /data/local/tmp/odji/analog.status 2>/dev/null)" % ANALOG_IDLE_CHECK
        first, deadline = None, self.dev.now() + 12.0
        while True:
            rc, out = self.dev.shell(cmd, timeout=8.0)
            if rc != 0:
                return False, "Could not ask the goggles about Analog."
            words = out.split()
            if "IDLE" in words:
                return True, ""
            stamp = next((w for w in words if w.startswith("AT=")), "AT=")
            first = first or stamp
            if stamp != first or stamp == "AT=" or self.dev.now() >= deadline:
                return False, "Analog is running on the goggles. Stop it there, then press Start again."
            self.dev.sleep(1.0)

    def check_encoder(self) -> tuple[bool, str]:
        mode = self.cfg.encoder
        if mode in SUPPORTED_ENCODERS:
            avail = self.dev.detect_encoder(only=mode, first=True)
            if mode in avail:
                self._take_encoder(mode)
                return True, ""
            for fallback in ENCODER_FALLBACKS.get(mode, ()):  # e.g. qsv-zc -> qsv-sys on Intel HD 620
                if fallback in self.dev.detect_encoder(only=fallback, first=True):
                    self._take_encoder(fallback)
                    return True, ""
            why = self.dev.encoder_reasons().get(mode)
            return False, "The chosen encoder (%s) doesn't work on this PC%s" % (mode, ": %s" % why if why else ".")
        avail = self.dev.detect_encoder(only="", first=True)
        if not avail:
            why = self.dev.encoder_reasons()
            return False, NO_ENCODER_TEXT + "".join("\n  %s: %s" % kv for kv in why.items())
        self._take_encoder(avail[0])
        return True, ""

    def _take_encoder(self, encoder: str) -> None:
        self.encoder = encoder
        self.cfg.fps = self.dev.encoder_fps(encoder, self.cfg.fps)

    def check_network(self) -> tuple[bool, str]:
        if self.cfg.transport == "usb-adb":
            return True, ""          # D1: no network address on the default path
        outcome = self.dev.ensure_host_ip()
        if outcome in ("NOTFOUND", "ERROR", "INACTIVE"):
            return False, "No usable DJI network adapter (%s)." % outcome
        for attempt in range(8):
            if self.dev.ping_host(RNDIS_HOST):
                return True, ""
            if attempt < 7:
                self.dev.sleep(0.5)
        return False, "No answer from %s." % RNDIS_HOST

    def run_checks(self, on_check: Callable[[str, str, str], None] = lambda *_: None) -> tuple[bool, str]:
        todo = (("usb", self.check_usb), ("adb", self.check_adb), ("compat", self.check_compat),
                ("analog", self.check_analog), ("encoder", self.check_encoder),
                ("network", self.check_network))
        for key, check in todo:
            on_check(key, "run", "")
            try:
                ok, msg = check()
            except Exception as exc:  # noqa: BLE001 - a failed check is a clean stop, never a crash
                ok, msg = False, str(exc) or type(exc).__name__
            if not ok:
                on_check(key, "fail", msg)
                return False, msg
            on_check(key, "done", msg if key == "compat" else "")
        on_check("switch", "run", "")
        return True, ""

    # ---- device steps ----

    def _root(self) -> bool:
        """device.py enable_adb_session root(): a root shell, and not one of an emulator or a rooted phone."""
        rc, out = self.dev.shell("id; echo DEV=$(getprop ro.product.device)", timeout=5.0)
        name = re.search(r"^DEV=(\S+)", out, re.M)
        return rc == 0 and "uid=0" in out and (name is None or "zv300" in name.group(1))

    def enable_adb_session(self, timeout_s: float = 20.0) -> tuple[bool, str]:
        """Developer access on: already root over adb? done. Else the USB control step (D2),
        then poll adb for the root shell. The real step runs over the USB control path, never
        an adb shell (adb is not up yet); the twin and the adapter both implement it."""
        if self._root():
            return True, "developer access already on"
        self.log("[n3] turning developer access on over USB...")
        ok, msg = self.dev.enable_developer_access()
        if not ok:
            return False, msg
        deadline = self.dev.now() + timeout_s
        while self.dev.now() < deadline:
            if self._root():
                return True, "developer access on (this session only; a reboot is stock)"
            self.dev.sleep(0.5)
        return False, "Timed out waiting for developer access."

    def ensure_scratch(self) -> tuple[bool, str]:
        """OpenN3Display v0.6.3 ensure_scratch, ported: create our folder, and if a fresh N3's /data/local/tmp
        carries a label that blocks even root's mkdir, relabel it once through the dji_services context and try
        again. Read-only up to the relabel, and a read/push step overall: the DJI screen is still on, so a
        failure here owes no restore. The relabel never touches OpenN3Display's odji folder (D3)."""
        create = "mkdir -p %s && [ -w %s ] && [ -x %s ]" % (DEVICE_SCRATCH, DEVICE_SCRATCH, DEVICE_SCRATCH)
        rc, out = self.dev.shell(create)
        if rc == 0:
            return True, ""
        why = (out or "").strip() or "Permission denied"
        _, idout = self.dev.shell("id")
        if "Permission denied" not in why or "uid=0" not in (idout or ""):
            return False, "could not create %s on the goggles: %s" % (DEVICE_SCRATCH, why)
        # Blocked as root: a fresh-N3 SELinux label. Relabel through dji_services, which ADB root cannot do.
        self.log("[n3] the goggles block %s; unlocking it..." % DEVICE_SCRATCH)
        try:
            rc2, err = self.dev.run_in_dji_services(UNLOCK_SCRATCH)
        except NotImplementedError:
            return False, "could not create %s on the goggles: %s" % (DEVICE_SCRATCH, why)
        if rc2 != 0:
            return False, ("the goggles block %s, and unlocking it failed: %s"
                           % (DEVICE_SCRATCH, err or "rc=%d" % rc2))
        rc, out = self.dev.shell(create)
        if rc != 0:
            why = (out or "").strip() or "Permission denied"
            return False, "the goggles still block %s after unlocking it: %s" % (DEVICE_SCRATCH, why)
        return True, ""

    def sync_receiver(self) -> tuple[bool, str]:
        """Push n3_video0_rx to our folder, SHA-256 before push and on the device (review 39). ensure_scratch
        first, so a fresh N3 whose /data/local/tmp label blocks mkdir is unlocked rather than failing the push."""
        data = self.dev.receiver_bytes()
        want = hashlib.sha256(data).hexdigest()
        if want != RECEIVER_SHA256:
            return False, ("the bundled receiver does not match the pinned SHA-256 "
                           "(have %s, want %s); nothing was pushed." % (want[:12], RECEIVER_SHA256[:12]))
        ok, msg = self.ensure_scratch()
        if not ok:
            return False, msg
        rc, cur = self.dev.shell('sha256sum %s 2>/dev/null | cut -d" " -f1' % DEVICE_RX)
        if rc == 0 and cur.strip() == want:
            return True, "receiver up to date (%s)" % want[:12]
        ok, msg = self.dev.push_file(data, DEVICE_RX)
        if not ok:
            return False, "adb push failed: %s" % msg
        rc, got = self.dev.shell('chmod 755 %s && sha256sum %s | cut -d" " -f1' % (DEVICE_RX, DEVICE_RX))
        got = got.strip().split("\n")[-1].strip() if got.strip() else ""
        if got != want:
            self.dev.shell("rm -f %s" % DEVICE_RX)
            return False, "receiver SHA-256 mismatch after push (device=%s); removed." % (got[:12] or "?")
        return True, "synced %s (%s)" % (DEVICE_RX, want[:12])

    def verify_device_receiver(self) -> bool:
        """The second SHA-256 check, right before launch (review 39)."""
        rc, got = self.dev.shell('sha256sum %s 2>/dev/null | cut -d" " -f1' % DEVICE_RX)
        return rc == 0 and got.strip() == RECEIVER_SHA256

    def stop_video0_receiver(self) -> bool:
        """SIGKILL any old receiver of ours by its folder path (D3), confirm it is gone. Before that the helper a
        receiver leaves behind when its PC vanished (n3_v0_restore): it would bring the DJI screen back in the middle of
        the next start (device.py _stop_video0_receiver; missing here up to 1.10.0)."""
        self.dev.shell("pkill -f '[n]3_v0_restore' 2>/dev/null; pkill -f '%s' 2>/dev/null || true" % RX_PKILL)
        deadline = self.dev.now() + 2.0
        while self.dev.now() < deadline:
            rc, out = self.dev.shell("pgrep -f '%s' 2>/dev/null" % RX_PGREP)
            if not out.strip():
                return True
            self.dev.sleep(0.15)
        self.dev.shell("pkill -9 -f '%s' 2>/dev/null || true" % RX_PKILL)
        deadline = self.dev.now() + 2.0
        while self.dev.now() < deadline:
            rc, out = self.dev.shell("pgrep -f '%s' 2>/dev/null" % RX_PGREP)
            if not out.strip():
                return True
            self.dev.sleep(0.15)
        return False

    def stop_stock_ui(self, timeout_s: float = STOP_UI_TIMEOUT_S) -> tuple[bool, str]:
        """v0.6.3 stop_stock_ui, plain branch: setprop 0, poll stopped & 0x1c00==0, escalate."""
        self.log("[n3] stopping the DJI screen (setprop dji.glasses_service 0)...")
        rc, _ = self.dev.shell("setprop dji.glasses_service 0")
        if rc != 0:
            return False, "setprop 0 failed"
        t0 = self.dev.now()
        stopped = False
        escalated = False
        while self.dev.now() - t0 < timeout_s:
            _, st = self.dev.shell("getprop init.svc.dji_glasses")
            _, mb = self.dev.shell("grep -c 0x1c00 /proc/net/unix 2>/dev/null")
            st = st.strip()
            mb = mb.strip()
            if st == "stopped" and (mb == "0" or mb == ""):
                stopped = True
                break
            if st == "stopped" and not escalated and (self.dev.now() - t0) >= 2.5:
                escalated = True
                self.dev.shell("pkill -x dji_glasses 2>/dev/null; killall dji_glasses 2>/dev/null")
            self.dev.sleep(0.25)
        if not stopped:
            self.dev.shell("setprop dji.glasses_service 1")
            return False, "the DJI screen did not stop in %ds" % int(timeout_s)
        self.dev.sleep(1.0)
        return True, "DJI screen stopped"

    def launch_receiver(self) -> None:
        hud = " --hud" if self.cfg.show_hud else ""
        cmd = ("nohup %s --port %d --width %d --height %d --nframes %d --max-queued %d%s > %s 2>&1 </dev/null &"
               % (DEVICE_RX, self.cfg.port, self.cfg.width, self.cfg.height, NFRAMES, MAX_QUEUED, hud, DEVICE_LOG))
        self.log("[n3] launching the receiver (zero /vendor writes): %s" % DEVICE_RX)
        self.dev.shell(cmd, timeout=10.0)

    def wait_listen(self, timeout_s: Optional[float] = None) -> bool:
        if timeout_s is None:
            timeout_s = self.cfg.listen_timeout_s
        port_hex = "%04X" % self.cfg.port
        t0 = self.dev.now()
        deadline = t0 + timeout_s
        while self.dev.now() < deadline:
            rc, hit = self.dev.shell('grep -i ":%s .* 0A " /proc/net/tcp /proc/net/tcp6 2>/dev/null' % port_hex)
            if hit.strip():
                return True
            if (self.dev.now() - t0) >= 1.5:
                rc, alive = self.dev.shell("pgrep -f '%s' 2>/dev/null" % RX_PGREP)
                if not alive.strip():
                    _, tail = self.dev.shell("tail -n 20 %s 2>&1" % DEVICE_LOG)
                    self.log("[n3] the receiver exited before it listened: %s" % (tail.strip() or "no log"))
                    return False
            self.dev.sleep(0.3)
        self.log("[n3] the receiver did not listen on %d in %ds" % (self.cfg.port, int(timeout_s)))
        return False

    def setup_usb_forward(self) -> tuple[bool, str]:
        ok, msg = self.dev.adb_forward(self.cfg.port, self.cfg.port)
        if not ok:
            return False, msg
        self.log("[n3] USB ADB forward active: 127.0.0.1:%d -> goggles:%d (no RNDIS IP)"
                 % (self.cfg.port, self.cfg.port))
        return True, "forwarded"

    def start_receiver(self, on_check: Callable[[str, str, str], None] = lambda *_: None) -> tuple[bool, str]:
        """run_checks, then the device steps; on any failure after the first display change, restore."""
        ok, msg = self.run_checks(on_check)
        if not ok:
            return False, msg
        why = self.dev.before_change()      # the goggles are known now and nothing on them was changed yet
        if why:
            return False, why
        ok, msg = self.sync_receiver()      # a read/push: the DJI screen is still up, no restore owed
        if not ok:
            return False, msg
        if not self.verify_device_receiver():
            self.dev.shell("rm -f %s" % DEVICE_RX)
            return False, "the receiver on the goggles did not match the pinned SHA-256; not launched."
        try:
            # The pending-restore helper of a crashed run is killed in here, so from this point a failure must restore
            # (else a run that had already stopped the DJI screen leaves it off): review 1.10.1 point 4.
            if not self.stop_video0_receiver():
                self.restore_stock_ui()
                return False, "an old receiver process did not terminate."
            ok, msg = self.stop_stock_ui()  # first display change: from here a failure must restore
            if not ok:
                return False, msg
            self.launch_receiver()
            if not self.wait_listen():
                self.restore_stock_ui()
                return False, "the receiver did not start."
            if self.cfg.transport == "usb-adb":
                ok, msg = self.setup_usb_forward()
                if not ok:
                    self.restore_stock_ui()
                    return False, msg
            else:
                if not self.dev.ping_host(RNDIS_HOST):
                    self.restore_stock_ui()
                    return False, "No answer from %s." % RNDIS_HOST
            return True, "receiver ready"
        except BaseException:
            try:
                self.restore_stock_ui()
            except Exception:
                pass
            raise

    def stream(self, _stop=None) -> int:
        """The PC screen to the receiver until Stop. OpenN3Display's StreamWorker.run: its own sender or FFmpeg.

        An encoder that passed its test and still sends no picture is not the end: the next one that works here takes
        over. The receiver is started anew for it: 3 s after a link it lost, it ends and brings the DJI screen back."""
        import threading
        stop = _stop or threading.Event()
        encoder = self.encoder or (self.cfg.encoder if self.cfg.encoder in SUPPORTED_ENCODERS else "d3d11-nvenc")
        tried = []
        while True:
            frames = (self._stream_sender if encoder == SENDER else self._stream_ffmpeg)(encoder, stop)
            if frames or stop.is_set() or self.cfg.encoder != "auto":
                return frames
            tried.append(encoder)
            if len(tried) >= 3:
                return frames
            left = self.dev.detect_encoder(only="", first=True, skip=tuple(tried))
            if not left or left[0] in tried:
                return frames
            encoder = left[0]
            self._take_encoder(encoder)
            self.log("[n3] trying the next encoder: %s" % encoder)
            if not self._receiver_again():
                return 0

    def _receiver_again(self) -> bool:
        # review 1.10.1 point 5: if the cable moved to other goggles with adb during the encoder tests, send them
        # nothing. _root() checks the one adb device is still a zv300 at uid=0.
        if not self._root():
            return False
        if not self.stop_video0_receiver() or not self.stop_stock_ui()[0]:
            return False
        self.launch_receiver()
        return self.wait_listen()

    def _say_start(self, encoder: str) -> str:
        host = self.cfg.effective_host()
        self.log("[n3] PC screen -> %s:%d  %dx%d@%dfps  %s  %s (OpenN3Display v0.6.3 path)"
                 % (host, self.cfg.port, self.cfg.width, self.cfg.height, self.cfg.fps, self.cfg.bitrate, encoder))
        return host

    @staticmethod
    def _end_with_us(proc) -> None:
        """OpenN3Display child_process.end_with_app: a hard exit of this program takes the child with it."""
        folder = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "eyepiece-pc")
        if folder not in sys.path:
            sys.path.append(folder)
        try:
            import capture_pace
            capture_pace.kill_on_exit(proc)
        except Exception:  # noqa: BLE001 - the stream runs without the job as well
            pass

    @staticmethod
    def _end(proc) -> None:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(2)

    def _stream_sender(self, encoder: str, stop) -> int:
        """OpenN3Display's _run_native_dxgi_nvenc: n3_dxgi_nvenc.exe takes, encodes and sends the screen by itself;
        this reads its STATS and LINK lines. It reconnects for cfg.reconnect_s after a dropped link."""
        import threading
        from collections import deque
        import n3_encode
        # review 1.10.1 point 6: the sender passed its test but is gone or blocked now (a scanner took the file, or
        # Popen fails). Not the end of the run: 0 frames lets stream() try the next encoder, as a dead FFmpeg does.
        try:
            cmd = n3_encode.sender_cmd(self.dev.find_sender(), self.cfg)
        except (RuntimeError, OSError) as exc:
            self.log("[n3] the sender could not be started (%s); trying the next encoder" % exc)
            return 0
        self._say_start(encoder)
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        try:
            proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    text=True, encoding="utf-8", errors="replace", bufsize=1, creationflags=flags)
        except OSError as exc:
            self.log("[n3] the sender could not be started (%s); trying the next encoder" % exc)
            return 0
        self._end_with_us(proc)
        seen = {"frames": 0, "last": ""}
        links: deque = deque(maxlen=RECONNECTS_MAX)
        errors: deque = deque(maxlen=32)
        gone = threading.Event()

        def read_out():
            for line in proc.stdout:
                line = line.strip()
                stats = n3_encode.STATS_LINE.match(line)
                if stats:
                    if not seen["frames"]:
                        self.log("[n3] the first picture is on its way to the goggles")
                    seen["frames"], seen["last"] = int(stats.group(1)), line
                    continue
                link = n3_encode.LINK_LINE.match(line)
                if link:
                    self.log("[n3] sender: %s" % line)
                    if link.group(1) == "connected":
                        links.append(time.monotonic())
                        if len(links) == RECONNECTS_MAX and links[-1] - links[0] < RECONNECTS_IN_S:
                            gone.set()

        def read_err():
            for line in proc.stderr:
                if line.strip():
                    errors.append(line.strip())
                    self.log("[n3] sender: %s" % line.strip())

        readers = [threading.Thread(target=t, daemon=True) for t in (read_out, read_err)]
        for t in readers:
            t.start()
        try:
            while proc.poll() is None and not stop.is_set() and not gone.is_set():
                stop.wait(0.1)
        finally:
            ended_itself = proc.poll()
            self._end(proc)
            for t in readers:
                t.join(1.0)
            for pipe in (proc.stdout, proc.stderr):
                try:
                    pipe.close()
                except (OSError, ValueError):
                    pass
        if gone.is_set():
            self.log("[n3] the receiver on the goggles keeps closing the connection: the stream is ended")
        elif ended_itself and not stop.is_set():
            self.log("[n3] the sender ended with code %d: %s" % (ended_itself, " | ".join(errors)[-600:] or "no reason given"))
        self.log("[n3] stream ended after %d frames%s" % (seen["frames"], " (%s)" % seen["last"] if seen["last"] else ""))
        return seen["frames"]

    def _stream_ffmpeg(self, encoder: str, stop) -> int:
        """FFmpeg -> Annex-B AU framing -> TCP [u32 LE len][AU]. OpenN3Display's loop."""
        ffmpeg = self.dev.find_ffmpeg()
        cmd = build_ffmpeg_cmd(ffmpeg, encoder, self.cfg.width, self.cfg.height, self.cfg.fps,
                               self.cfg.bitrate, self.cfg.bufsize, self.cfg.gop,
                               self.cfg.output_idx if self.cfg.dda_output_idx is None else self.cfg.dda_output_idx,
                               dda_device_args=tuple(self.cfg.dda_device_args))
        sock = self.dev.connect_stream(self._say_start(encoder), self.cfg.port)
        try:
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError:
            pass
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        err = tempfile.TemporaryFile()
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=err, bufsize=0, creationflags=flags)
        self._end_with_us(proc)
        buf = bytearray()
        frames = 0
        fd = proc.stdout.fileno()
        try:
            while not stop.is_set():
                try:
                    chunk = os.read(fd, 65536)
                except OSError:
                    break
                if not chunk:
                    for au in split_aus(buf, flush=True):
                        sock.sendall(frame_au(au))
                        frames += 1
                    break
                buf.extend(chunk)
                for au in split_aus(buf):
                    if stop.is_set():
                        break
                    sock.sendall(frame_au(au))
                    frames += 1
        finally:
            self._end(proc)
            try:
                proc.stdout.close()
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass
        if not frames and not stop.is_set():
            err.seek(0)
            why = err.read().decode("utf-8", "replace").strip()
            self.log("[n3] FFmpeg (%s) gave no picture: %s" % (encoder, why[-400:] or "no reason given"))
        err.close()
        self.log("[n3] stream ended after %d frames" % frames)
        return frames

    def restore_stock_ui(self, timeout_s: float = RESTORE_TIMEOUT_S) -> tuple[bool, str]:
        """v0.6.3 restore_stock_ui, plain branch: SIGKILL rx, setprop 1, verify running; undo forward."""
        self.log("[n3] restoring the DJI screen...")
        self.stop_video0_receiver()
        if self.cfg.transport == "usb-adb":
            self.dev.adb_remove_forward(self.cfg.port)
        self.dev.shell("rm -rf %s" % DEVICE_SCRATCH)
        rc, _ = self.dev.shell("setprop dji.glasses_service 1")
        if rc != 0:
            return False, "setprop dji.glasses_service 1 failed"
        t0 = self.dev.now()
        while self.dev.now() - t0 < timeout_s:
            _, p1 = self.dev.shell("getprop dji.glasses_service")
            _, p2 = self.dev.shell("getprop init.svc.dji_glasses")
            _, mb = self.dev.shell("grep -q 0x1c00 /proc/net/unix 2>/dev/null; echo $?")
            if p1.strip() == "1" and p2.strip() == "running" and mb.strip() == "0":
                self.log("[n3] the DJI screen is back")
                return True, "stock UI running"
            self.dev.sleep(0.4)
        return False, "the DJI screen did not come back; switch the goggles off and on."

    def run(self, on_check: Callable[[str, str, str], None] = lambda *_: None, _stop=None) -> int:
        ok, msg = self.start_receiver(on_check)
        if not ok:
            self.log("[n3] the stream didn't start: %s" % msg)
            return 1
        try:
            frames = self.stream(_stop=_stop)
            return 0 if frames else 1
        except OSError as exc:
            self.log("[n3] the stream stopped: %s" % exc)
            return 1
        finally:
            try:
                self.restore_stock_ui()
            except OSError as exc:
                self.log("[n3] could not reach the goggles to restore (%s); power-cycle to be sure."
                         % type(exc).__name__)


# The pinned receiver SHA-256 (goggles-mods/dist-n3-video0/SHA256SUMS.txt). S1 pins the
# v0.6.3 build here once the receiver is rebuilt from v0.6.3 source; a test keeps the two equal.
RECEIVER_SHA256 = "e782bdf82ee717d8882f9449e1c7204262514e212f6c732b0b44a0d9e4f90689"
