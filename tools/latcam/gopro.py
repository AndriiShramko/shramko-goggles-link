"""GoPro HERO13 control for the latency stand (wired USB, Open GoPro HTTP API 2.0).

Standard library only. The camera is a USB NCM network device; it serves HTTP on
port 8080 at x.y.z.51 of the 172.16-31 subnet the host adapter gets (the host is
usually x.y.z.53 or .54). Endpoint knowledge reused from the owner's gopro-sync
repository (src/wired_gopro.py, docs/api/settings-recording.md).

What this module never does: delete media, format the card, change any setting
it did not save first. Paths with "delete", "format" or "erase" are refused in
Camera.get() itself, so no caller can reach them through this module.

Command line (python tools/latcam/gopro.py --help):
  find | info | state | keepalive | save | modes | set-mode | start | stop |
  record | list | download-newest | restore | rehearse

Module interface for run.py: set_mode, start, stop, download_newest, restore
(see the section "interface used by tools/latcam/run.py").
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

PORT = 8080
TIMEOUT_S = 5.0
KEEP_ALIVE_PERIOD_S = 3.0
FORBIDDEN_PATH_WORDS = ("delete", "format", "erase")

# HERO13 setting IDs (legacy setting 3 "Frames Per Second" is not supported on HERO13).
S_RESOLUTION = 2
S_FRAME_RATE = 234
S_FRAMING = 232
S_LENS = 121
S_HYPERSMOOTH = 135
S_AUTO_POWER_DOWN = 59
# Protune exposure (gopro-sync docs/api/settings-recording.md; Control Mode Pro, 175=1, required).
# There is no "exposure lock" ID: the lock is a fixed shutter + ISO min == ISO max + fixed WB.
S_SHUTTER = 145
S_ISO_MIN = 102
S_ISO_MAX = 13
S_WHITE_BALANCE = 115

LENS_OPTIONS = {"linear": 4, "wide": 0}
SHUTTER_OPTIONS = {"auto": 0, "1/60": 8, "1/120": 13, "1/240": 18, "1/480": 22, "1/960": 23}
ISO_OPTIONS = {"100": 8, "200": 7, "400": 2, "800": 4, "1600": 1, "3200": 3, "6400": 0}
WB_OPTIONS = {"auto": 0, "5000K": 12, "5500K": 2, "native": 4}
HYPERSMOOTH_OFF = 0

# Status IDs.
ST_BATTERY_BARS = "2"      # 4 = charging (powered over USB)
ST_BUSY = "8"
ST_ENCODING = "10"
ST_SD_REMAINING_KB = "54"
ST_BATTERY_PCT = "70"
ST_PRESET_GROUP = "96"
ST_PRESET_ID = "97"

# Named modes: ordered (setting, option) pairs. Order matters: the camera refuses
# a frame rate the current resolution does not offer, so resolution goes first.
# 240 fps verified on this HERO13 (H24.01.01.30.72) 2026-12-01: accepted at
# 2.7K 16:9 and 1080 16:9, refused at 4K 16:9 (4K offers 120/60/30/24 only).
MODES: dict[str, list[tuple[int, int]]] = {
    "hfr240-2.7k": [(S_FRAMING, 1), (S_RESOLUTION, 4), (S_FRAME_RATE, 0)],
    "hfr240-1080": [(S_FRAMING, 1), (S_RESOLUTION, 9), (S_FRAME_RATE, 0)],
    "hfr120-4k": [(S_FRAMING, 1), (S_FRAME_RATE, 1), (S_RESOLUTION, 1)],
}
DEFAULT_MODE = "hfr240-2.7k"

# Settings saved before any change and written back by restore().
SAVED_SETTINGS = (S_FRAMING, S_RESOLUTION, S_FRAME_RATE, S_LENS, S_HYPERSMOOTH,
                  S_AUTO_POWER_DOWN, S_SHUTTER, S_ISO_MIN, S_ISO_MAX, S_WHITE_BALANCE)


class CameraError(RuntimeError):
    pass


class Response:
    def __init__(self, status: int, body: bytes):
        self.status = status
        self.body = body

    def json(self):
        return json.loads(self.body.decode("utf-8")) if self.body.strip() else {}


def discover_ips(ipconfig_text: str | None = None) -> list[str]:
    """Candidate camera IPs from `ipconfig /all`: any 172.16-31 host address or
    gateway maps to x.y.z.51. GOPRO_IP in the environment overrides."""
    if os.environ.get("GOPRO_IP"):
        return [os.environ["GOPRO_IP"]]
    if ipconfig_text is None:
        try:
            ipconfig_text = subprocess.run(
                ["ipconfig", "/all"], capture_output=True, text=True,
                errors="replace", check=False).stdout
        except OSError:
            return []
    out: list[str] = []
    for m in re.finditer(r"(\d+)\.(\d+)\.(\d+)\.(\d+)", ipconfig_text):
        a, b = int(m.group(1)), int(m.group(2))
        if a == 172 and 16 <= b <= 31:
            cand = f"{a}.{b}.{m.group(3)}.51"
            if cand not in out:
                out.append(cand)
    return out


def find_camera(port: int = PORT) -> "Camera":
    for ip in discover_ips():
        cam = Camera(ip, port)
        try:
            if "model_name" in cam.info():
                return cam
        except (CameraError, OSError):
            continue
    raise CameraError("no GoPro answered on a 172.16-31.x.51 USB address")


class Camera:
    def __init__(self, host: str, port: int = PORT, timeout: float = TIMEOUT_S):
        self.host = host
        self.base = f"http://{host}:{port}"
        self.timeout = timeout
        self._ka_stop = threading.Event()
        self._ka_thread: threading.Thread | None = None

    # -- transport -----------------------------------------------------------
    def get(self, path: str, timeout: float | None = None) -> Response:
        low = path.lower()
        if any(w in low for w in FORBIDDEN_PATH_WORDS):
            raise CameraError(f"refused: this module never calls {path}")
        req = urllib.request.Request(self.base + path, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=timeout or self.timeout) as r:
                return Response(r.status, r.read())
        except urllib.error.HTTPError as e:
            return Response(e.code, e.read() or b"")
        except (urllib.error.URLError, OSError) as e:
            raise CameraError(f"{self.base}{path}: {e}") from e

    def get_json(self, path: str):
        r = self.get(path)
        if r.status != 200:
            raise CameraError(f"{path} -> HTTP {r.status}: {r.body[:200]!r}")
        return r.json()

    # -- lifecycle -----------------------------------------------------------
    def info(self) -> dict:
        return self.get_json("/gopro/camera/info")

    def state(self) -> dict:
        return self.get_json("/gopro/camera/state")

    def enable_wired(self) -> int:
        # 500 means "already enabled" on HERO cameras; both count as success.
        return self.get("/gopro/camera/control/wired_usb?p=1").status

    def keep_alive(self) -> int:
        return self.get("/gopro/camera/keep_alive").status

    def start_keep_alive(self, period: float = KEEP_ALIVE_PERIOD_S) -> None:
        if self._ka_thread and self._ka_thread.is_alive():
            return
        self._ka_stop.clear()

        def loop():
            while not self._ka_stop.wait(period):
                try:
                    self.keep_alive()
                except CameraError:
                    pass

        self._ka_thread = threading.Thread(target=loop, daemon=True)
        self._ka_thread.start()

    def stop_keep_alive(self) -> None:
        self._ka_stop.set()

    def summary(self) -> dict:
        st = self.state()
        s, t = st.get("settings", {}), st.get("status", {})
        return {
            "powered_over_usb": t.get(ST_BATTERY_BARS) == 4,
            "battery_percent": t.get(ST_BATTERY_PCT),
            "sd_remaining_gib": round((t.get(ST_SD_REMAINING_KB) or 0) / 1048576, 1),
            "preset_group": t.get(ST_PRESET_GROUP),
            "preset_id": t.get(ST_PRESET_ID),
            "busy": t.get(ST_BUSY), "encoding": t.get(ST_ENCODING),
            "resolution": s.get(str(S_RESOLUTION)),
            "frame_rate": s.get(str(S_FRAME_RATE)),
            "framing": s.get(str(S_FRAMING)),
        }

    def wait_idle(self, timeout: float = 30.0) -> bool:
        t0 = time.monotonic()
        while time.monotonic() - t0 < timeout:
            t = self.state().get("status", {})
            if not t.get(ST_BUSY) and not t.get(ST_ENCODING):
                return True
            time.sleep(0.3)
        return False

    # -- settings ------------------------------------------------------------
    def get_setting(self, sid: int) -> int:
        return int(self.get_json(f"/gopro/camera/setting?setting={sid}")["option"])

    def set_setting(self, sid: int, option: int) -> Response:
        return self.get(f"/gopro/camera/setting?setting={sid}&option={option}")

    def save_settings(self, path: Path | str) -> dict:
        """Write the current preset and SAVED_SETTINGS (plus the full settings
        snapshot) to `path` BEFORE anything is changed."""
        st = self.state()
        s, t = st.get("settings", {}), st.get("status", {})
        data = {
            "saved_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "host": self.host,
            "preset_group": t.get(ST_PRESET_GROUP),
            "preset_id": t.get(ST_PRESET_ID),
            "settings": {str(k): s[str(k)] for k in SAVED_SETTINGS if str(k) in s},
            "all_settings": s,
        }
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(data, indent=1), encoding="utf-8")
        return data

    def apply(self, pairs: list[tuple[int, int]], passes: int = 3) -> dict:
        """Set pairs in order; repeat for the ones refused (403) because another
        pair had to change first. Returns {setting: final option}."""
        todo = list(pairs)
        for _ in range(passes):
            left = []
            for sid, opt in todo:
                if self.set_setting(sid, opt).status != 200:
                    left.append((sid, opt))
                time.sleep(0.3)
            todo = left
            if not todo:
                break
        s = self.state().get("settings", {})
        wrong = {sid: (opt, s.get(str(sid))) for sid, opt in pairs
                 if s.get(str(sid)) != opt}
        if wrong:
            raise CameraError(f"settings not applied (wanted, got): {wrong}")
        return {sid: opt for sid, opt in pairs}

    def set_mode(self, name: str, save_to: Path | str | None = None) -> dict:
        if name not in MODES:
            raise CameraError(f"unknown mode {name}; known: {', '.join(MODES)}")
        if save_to is not None and not Path(save_to).exists():
            self.save_settings(save_to)
        return self.apply(MODES[name])

    def restore(self, path: Path | str | dict) -> dict:
        """Load the saved preset, then write back the saved settings. The frame
        rate goes first and again last, since the resolution limits it.
        `path`: the file save_settings wrote, or its content as a dict."""
        data = path if isinstance(path, dict) else json.loads(Path(path).read_text(encoding="utf-8"))
        if data.get("preset_id") is not None:
            self.get(f"/gopro/camera/presets/load?id={data['preset_id']}")
            time.sleep(0.5)
        saved = {int(k): int(v) for k, v in data["settings"].items()}
        # Shutter right after the frame rate: on the HERO13 a shutter change resets
        # ISO min/max (seen 01.12.2026: shutter back to Auto left ISO at 9/9).
        order = sorted(saved, key=lambda k: (k != S_FRAME_RATE, k != S_SHUTTER, k))
        pairs = [(k, saved[k]) for k in order]
        if S_FRAME_RATE in saved:
            pairs.append((S_FRAME_RATE, saved[S_FRAME_RATE]))
        try:
            return self.apply(pairs)
        except CameraError:
            time.sleep(1.0)  # one more round for settings a later one reset
            return self.apply(pairs)

    # -- recording and media -------------------------------------------------
    def start(self) -> int:
        return self.get("/gopro/camera/shutter/start").status

    def stop(self) -> int:
        for _ in range(4):  # 503 = still finalizing
            code = self.get("/gopro/camera/shutter/stop").status
            if code != 503:
                return code
            time.sleep(1.0)
        return code

    def record(self, seconds: float) -> dict:
        code = self.start()
        if code != 200:
            raise CameraError(f"shutter start -> HTTP {code}")
        time.sleep(seconds)
        code = self.stop()
        if code != 200:
            raise CameraError(f"shutter stop -> HTTP {code}")
        self.wait_idle()
        return self.newest()

    def media(self) -> list[dict]:
        """Flat list of {dir, name, size, created} sorted oldest to newest."""
        out = []
        for d in self.get_json("/gopro/media/list").get("media", []):
            for f in d.get("fs", []):
                out.append({"dir": d.get("d"), "name": f.get("n"),
                            "size": int(f.get("s", 0)), "created": int(f.get("cre", 0))})
        out.sort(key=lambda m: (m["created"], m["name"]))
        return out

    def newest(self, ext: str = ".MP4") -> dict:
        clips = [m for m in self.media() if m["name"].upper().endswith(ext)]
        if not clips:
            raise CameraError("no clips on the card")
        return clips[-1]

    def download(self, item: dict, dest_dir: Path | str, retries: int = 3) -> Path:
        dest = Path(dest_dir) / item["name"]
        dest.parent.mkdir(parents=True, exist_ok=True)
        url = f"{self.base}/videos/DCIM/{item['dir']}/{item['name']}"
        got = -1
        for _ in range(retries):
            try:
                with urllib.request.urlopen(url, timeout=60) as r, dest.open("wb") as fh:
                    while True:
                        chunk = r.read(1 << 20)
                        if not chunk:
                            break
                        fh.write(chunk)
            except (urllib.error.URLError, OSError):
                time.sleep(1)
                continue
            got = dest.stat().st_size
            if not item.get("size") or got >= item["size"]:
                return dest
            time.sleep(1)  # truncated USB transfer: retry
        raise CameraError(f"download incomplete: {got} of {item.get('size')} bytes")

    def download_newest(self, dest_dir: Path | str) -> Path:
        return self.download(self.newest(), dest_dir)


# -- interface used by tools/latcam/run.py -------------------------------------
# saved = set_mode(...); start(); stop(); download_newest(dir); restore(saved)

STATE_DIR = Path(os.environ.get("LATCAM_STATE_DIR")
                 or Path.home() / ".latcam")  # saved-settings files (restore by hand: CLI restore)
_cam: Camera | None = None
_before: str | None = None  # newest clip name before start(), so a stale clip is never taken


def camera() -> Camera:
    """The camera of this process (found once; GOPRO_IP overrides discovery)."""
    global _cam
    if _cam is None:
        _cam = find_camera()
        _cam.enable_wired()
    return _cam


def _try(cam: Camera, sid: int, opt: int) -> bool:
    ok = cam.set_setting(sid, opt).status == 200
    time.sleep(0.3)
    return ok and cam.state().get("settings", {}).get(str(sid)) == opt


def set_mode(fps: int = 240, resolution: str = "2.7k", lens: str = "linear",
             shutter: str = "1/240", iso: str | None = "400", white_balance: str = "5500K",
             hypersmooth_off: bool = True, save_dir: Path | str | None = None) -> dict:
    """Save the current settings to a file, then set the recording mode.
    Resolution + frame rate are required (CameraError, settings put back). Lens,
    Hypersmooth off, shutter, ISO lock (min = max) and white balance are applied
    one by one; the result says which the camera took ('set') and which not
    ('not_set'). Returns the dict restore() needs."""
    cam = camera()
    mode = {("2.7k", 240): "hfr240-2.7k", ("1080", 240): "hfr240-1080"}.get(
        (str(resolution).lower(), int(fps)))
    if mode is None:
        raise CameraError(f"no mode for {resolution} at {fps} fps")
    path = Path(save_dir or STATE_DIR) / time.strftime("saved-settings-%Y%m%d-%H%M%S.json")
    data = cam.save_settings(path)
    saved = {"path": str(path), "data": data, "set": {}, "not_set": {}}
    cam.start_keep_alive()
    try:
        cam.apply(MODES[mode])
        saved["set"]["mode"] = mode
        wanted = [("lens", S_LENS, LENS_OPTIONS.get(lens))]
        if hypersmooth_off:
            wanted.append(("hypersmooth", S_HYPERSMOOTH, HYPERSMOOTH_OFF))
        wanted.append(("shutter", S_SHUTTER, SHUTTER_OPTIONS.get(shutter)))
        if iso is not None:
            wanted += [("iso_max", S_ISO_MAX, ISO_OPTIONS.get(str(iso))),
                       ("iso_min", S_ISO_MIN, ISO_OPTIONS.get(str(iso)))]
        wanted.append(("white_balance", S_WHITE_BALANCE, WB_OPTIONS.get(white_balance)))
        for name, sid, opt in wanted:
            if opt is not None and _try(cam, sid, opt):
                saved["set"][name] = opt
            else:
                saved["not_set"][name] = opt
        # the frame rate must survive the exposure settings
        s = cam.state().get("settings", {})
        if s.get(str(S_FRAME_RATE)) != dict(MODES[mode])[S_FRAME_RATE]:
            raise CameraError(f"frame rate changed to option {s.get(str(S_FRAME_RATE))}")
    except BaseException:
        restore(saved)
        raise
    return saved


def start() -> None:
    """Start recording; return when the camera reports encoding."""
    global _before
    cam = camera()
    try:
        _before = cam.newest()["name"]
    except CameraError:
        _before = None
    code = cam.start()
    if code != 200:
        raise CameraError(f"shutter start -> HTTP {code}")
    t0 = time.monotonic()
    while time.monotonic() - t0 < 5.0:
        if cam.state().get("status", {}).get(ST_ENCODING):
            return
        time.sleep(0.1)
    raise CameraError("camera did not report recording within 5 s")


def stop() -> None:
    """Stop recording; return when the file is closed (camera idle)."""
    cam = camera()
    code = cam.stop()
    if code != 200:
        raise CameraError(f"shutter stop -> HTTP {code}")
    if not cam.wait_idle():
        raise CameraError("camera still busy 30 s after stop")


def download_newest(dest_dir: Path | str) -> Path:
    """Copy the clip recorded since start() to dest_dir; refuses an older clip."""
    cam = camera()
    item = cam.newest()
    if _before is not None and item["name"] == _before:
        raise CameraError(f"no new clip on the card (newest is still {_before})")
    return cam.download(item, dest_dir)


def restore(saved: dict) -> dict:
    """Put back what set_mode saved (preset + settings); stop the keep-alive."""
    cam = camera()
    try:
        return cam.restore(saved["data"])
    finally:
        cam.stop_keep_alive()


def rehearse(seconds: float, dest: Path | str, **mode) -> dict:
    """Camera only: set_mode, record `seconds`, stop, download, restore (always)."""
    saved = set_mode(**mode)
    out = {"saved_file": saved["path"], "set": saved["set"], "not_set": saved["not_set"]}
    try:
        start()
        try:
            time.sleep(seconds)
        finally:
            stop()
        out["file"] = str(download_newest(dest))
    finally:
        out["restored"] = restore(saved)
    s = camera().state().get("settings", {})
    out["restore_check"] = {k: (v, s.get(k)) for k, v in saved["data"]["settings"].items()
                            if s.get(k) != v}
    return out


def _camera(args) -> Camera:
    if args.ip:
        return Camera(args.ip, args.port)
    return find_camera(args.port)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--ip", help="camera IP (default: discover; env GOPRO_IP)")
    ap.add_argument("--port", type=int, default=PORT)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("find", "info", "state", "modes", "start", "stop", "list"):
        sub.add_parser(name)
    p = sub.add_parser("keepalive")
    p.add_argument("--seconds", type=float, default=60)
    p = sub.add_parser("save")
    p.add_argument("out")
    p = sub.add_parser("set-mode")
    p.add_argument("mode", nargs="?", default=DEFAULT_MODE)
    p.add_argument("--save", required=True, help="settings file (written if absent)")
    p = sub.add_parser("record")
    p.add_argument("--seconds", type=float, default=3)
    p.add_argument("--dest", help="download the clip to this folder")
    p = sub.add_parser("download-newest")
    p.add_argument("dest")
    p = sub.add_parser("restore")
    p.add_argument("saved")
    p = sub.add_parser("rehearse", help="stand mode, record, download, restore (camera only)")
    p.add_argument("--seconds", type=float, default=4)
    p.add_argument("--resolution", default="2.7k", choices=("2.7k", "1080"))
    p.add_argument("dest")
    a = ap.parse_args(argv)
    if a.cmd == "rehearse":
        if a.ip:
            os.environ["GOPRO_IP"] = a.ip
        print(json.dumps(rehearse(a.seconds, a.dest, resolution=a.resolution), indent=1, default=str))
        return 0

    if a.cmd == "modes":
        print(json.dumps(MODES, indent=1))
        return 0
    cam = _camera(a)
    if a.cmd != "find":
        cam.enable_wired()
    out: object
    if a.cmd == "find":
        out = {"ip": cam.host, **cam.info()}
    elif a.cmd == "info":
        out = cam.info()
    elif a.cmd == "state":
        out = cam.summary()
    elif a.cmd == "keepalive":
        t_end = time.monotonic() + a.seconds
        n = 0
        while time.monotonic() < t_end:
            cam.keep_alive()
            n += 1
            time.sleep(KEEP_ALIVE_PERIOD_S)
        out = {"keep_alive_sent": n}
    elif a.cmd == "save":
        out = cam.save_settings(a.out)["settings"]
    elif a.cmd == "set-mode":
        out = cam.set_mode(a.mode, save_to=a.save)
    elif a.cmd == "start":
        out = {"start": cam.start()}
    elif a.cmd == "stop":
        out = {"stop": cam.stop()}
    elif a.cmd == "record":
        cam.start_keep_alive()
        try:
            item = cam.record(a.seconds)
            out = {"clip": item}
            if a.dest:
                out["file"] = str(cam.download(item, a.dest))
        finally:
            cam.stop_keep_alive()
    elif a.cmd == "list":
        out = cam.media()
    elif a.cmd == "download-newest":
        out = {"file": str(cam.download_newest(a.dest))}
    else:  # restore
        out = cam.restore(a.saved)
    print(json.dumps(out, indent=1, default=str))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except CameraError as e:
        print(f"error: {e}", file=sys.stderr)
        sys.exit(2)
