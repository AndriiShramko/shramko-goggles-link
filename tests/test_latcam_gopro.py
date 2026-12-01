"""tools/latcam/gopro.py against a tiny fake GoPro HTTP camera on localhost."""
import importlib.util
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location(
    "latcam_gopro", os.path.join(_ROOT, "tools", "latcam", "gopro.py"))
gopro = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gopro)

CLIP = bytes(range(256)) * 400  # 102400 bytes


class FakeCam:
    """HERO13-like rules: 240 fps (234=0) only below 4K; no delete endpoint."""

    def __init__(self):
        self.settings = {"2": 1, "234": 1, "232": 1, "121": 4, "135": 1, "59": 0}
        self.preset = 6
        self.encoding = 0
        self.files = [{"n": "GX010001.MP4", "cre": "100", "s": str(len(CLIP))}]
        self.calls = []

    def handle(self, path, q):
        self.calls.append(path)
        if path == "/gopro/camera/info":
            return 200, {"model_name": "HERO13 Black", "firmware_version": "H24.01.01.30.72"}
        if path == "/gopro/camera/state":
            return 200, {"settings": dict(self.settings),
                         "status": {"2": 4, "8": 0, "10": self.encoding, "54": 1048576,
                                    "70": 42, "96": 1000, "97": self.preset}}
        if path in ("/gopro/camera/keep_alive", "/gopro/camera/control/wired_usb"):
            return 200, {}
        if path == "/gopro/camera/presets/load":
            self.preset = int(q["id"][0])
            return 200, {}
        if path == "/gopro/camera/setting":
            sid = q["setting"][0]
            if "option" not in q:
                return 200, {"option": self.settings[sid]}
            opt = int(q["option"][0])
            if self.encoding:
                return 409, {}
            if sid == "234" and opt == 0 and self.settings["2"] == 1:
                return 403, {"available_options": [{"id": 1}, {"id": 5}]}
            if sid == "2" and opt == 1 and self.settings["234"] == 0:
                return 403, {"available_options": [{"id": 4}, {"id": 9}]}
            self.settings[sid] = opt
            if sid == "145":  # HERO13: a shutter change resets ISO min/max (seen 01.12.2026)
                self.settings["13"] = self.settings["102"] = 9
            return 200, {}
        if path == "/gopro/camera/shutter/start":
            self.encoding = 1
            return 200, {}
        if path == "/gopro/camera/shutter/stop":
            self.encoding = 0
            n = len(self.files) + 1
            self.files.append({"n": f"GX01000{n}.MP4", "cre": str(100 + n), "s": str(len(CLIP))})
            return 200, {}
        if path == "/gopro/media/list":
            return 200, {"media": [{"d": "100GOPRO", "fs": list(self.files)}]}
        if path.startswith("/videos/DCIM/100GOPRO/"):
            return 200, CLIP
        return 404, {}


def _serve(cam):
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            u = urlparse(self.path)
            code, body = cam.handle(u.path, parse_qs(u.query))
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def _setup():
    fake = FakeCam()
    srv = _serve(fake)
    return fake, srv, gopro.Camera("127.0.0.1", srv.server_address[1])


def test_start_stop_list_download(tmp_path):
    fake, srv, cam = _setup()
    try:
        assert cam.info()["model_name"] == "HERO13 Black"
        assert cam.summary()["powered_over_usb"] is True
        assert cam.start() == 200 and fake.encoding == 1
        assert cam.stop() == 200 and fake.encoding == 0
        names = [m["name"] for m in cam.media()]
        assert names == ["GX010001.MP4", "GX010002.MP4"]
        item = cam.record(0.05)
        assert item["name"] == "GX010003.MP4"
        path = cam.download_newest(tmp_path)
        assert path.name == "GX010003.MP4" and path.read_bytes() == CLIP
    finally:
        srv.shutdown()


def test_set_mode_then_restore(tmp_path):
    fake, srv, cam = _setup()
    saved = tmp_path / "saved.json"
    try:
        cam.set_mode("hfr240-2.7k", save_to=saved)
        assert fake.settings["2"] == 4 and fake.settings["234"] == 0
        assert json.loads(saved.read_text())["settings"]["2"] == 1
        fake.preset = 0
        cam.restore(saved)
        assert fake.settings["2"] == 1 and fake.settings["234"] == 1
        assert fake.preset == 6
    finally:
        srv.shutdown()


def test_run_interface_mode_record_restore(tmp_path, monkeypatch):
    """The module functions run.py calls: set_mode -> start -> stop -> download_newest -> restore."""
    fake, srv, cam = _setup()
    fake.settings.update({"145": 0, "102": 8, "13": 1, "115": 0})
    monkeypatch.setattr(gopro, "_cam", cam)
    before = dict(fake.settings)
    try:
        saved = gopro.set_mode(fps=240, resolution="2.7k", lens="linear", shutter="1/240",
                               save_dir=tmp_path)
        assert fake.settings["2"] == 4 and fake.settings["234"] == 0
        assert fake.settings["145"] == 18 and fake.settings["102"] == fake.settings["13"] == 2
        assert set(saved["set"]) >= {"mode", "lens", "shutter", "iso_min", "iso_max"}
        assert saved["not_set"] == {}
        gopro.start()
        assert fake.encoding == 1
        gopro.stop()
        assert fake.encoding == 0
        path = gopro.download_newest(tmp_path / "clips")
        assert path.name == "GX010002.MP4" and path.read_bytes() == CLIP
        gopro.restore(saved)
        assert fake.settings == before
        # a clip that was already on the card before start() is never taken as the new one
        gopro.start()
        fake.encoding = 0  # recording ended without a new file on the card
        try:
            gopro.download_newest(tmp_path / "clips")
            raise AssertionError("stale clip accepted")
        except gopro.CameraError:
            pass
    finally:
        cam.stop_keep_alive()
        srv.shutdown()


def test_never_deletes_or_formats():
    fake, srv, cam = _setup()
    try:
        for p in ("/gopro/media/delete/file?path=100GOPRO/GX010001.MP4",
                  "/gp/gpControl/command/storage/delete/all", "/gopro/camera/format"):
            try:
                cam.get(p)
            except gopro.CameraError:
                pass
            else:
                raise AssertionError(f"{p} was not refused")
        assert not any("delete" in c or "format" in c for c in fake.calls)
        assert not hasattr(cam, "delete_file")
    finally:
        srv.shutdown()


def test_discover_ips_from_ipconfig_text(monkeypatch):
    monkeypatch.delenv("GOPRO_IP", raising=False)
    text = "IPv4 Address. . . : 172.25.117.53\nIPv4 Address. . . : 192.168.1.5\n"
    assert gopro.discover_ips(text) == ["172.25.117.51"]
