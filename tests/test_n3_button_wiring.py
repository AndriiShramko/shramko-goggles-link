"""The N3 picture button must run the NEW chain (orchestrator/n3_screen.py via n3_transport),
not the old n3_video0/n3_adb picture path. The window's button (gui/goggles.py n3_stream ->
gui/jsapi.py -> Session.run_session) runs the launcher with N3_STREAM_FLAG, which lands in
shramko_goggles_link.n3_stream_mode. The launcher makes the device, hands it the read-only Keep question
and shares it with n3_transport.run_screen, whose chain does the rest. This covers that call: a supported firmware reaches run_screen and never
n3_video0.run; an unsupported firmware / encoder is refused before any device is touched.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "orchestrator"))

import shramko_goggles_link as sgl  # noqa: E402
import n3_transport  # noqa: E402
import n3_video0  # noqa: E402
import n3_adb  # noqa: E402
import deadman  # noqa: E402


def _no_old_path(*a, **k):
    raise AssertionError("the old n3_video0 picture path must not be reached from the button")


class _FakeDev:
    """A device whose bring-up succeeds and whose adb reports no Analog-Keep, so the button reaches
    the chain. The real bring-up/Keep pre-flight are covered by test_gui_181_models and the
    fresh-machine test."""
    def __init__(self, firmware=None, log=None):
        self.firmware = firmware

    def enable_developer_access(self):
        return True, ""

    def shell(self, cmd, timeout=20.0):
        return 0, ""          # no Analog-Keep found

    def on_stop(self):
        pass


def _pass_preflight(monkeypatch):
    monkeypatch.setattr(n3_transport, "RealN3Device", _FakeDev)
    monkeypatch.setattr(sgl, "environment_report", lambda: "Graphics: a card")       # it reads this PC's USB list


def test_button_runs_the_new_chain_not_the_old_path(monkeypatch):
    _pass_preflight(monkeypatch)
    calls = {}
    monkeypatch.setattr(n3_transport, "run_screen",
                        lambda firmware=None, encoder=None, log=None, dev=None, monitor=None: calls.update(run_screen=firmware) or 0)
    monkeypatch.setattr(n3_video0, "run", _no_old_path)
    monkeypatch.setattr(deadman, "install", lambda *a, **k: None)

    rc = sgl.n3_stream_mode([sgl.N3_STREAM_FLAG, "%s=01.00.0900" % sgl.N3_FW_FLAG])
    assert rc == 0
    assert calls.get("run_screen") == "01.00.0900"   # the new chain ran, with the gated firmware


def test_unsupported_firmware_is_refused_before_any_device(monkeypatch):
    reached = {"transport": False, "old": False, "dev": False}
    monkeypatch.setattr(n3_transport, "RealN3Device",
                        lambda *a, **k: reached.__setitem__("dev", True) or _FakeDev())
    monkeypatch.setattr(n3_transport, "run_screen",
                        lambda **k: reached.__setitem__("transport", True) or 0)
    monkeypatch.setattr(n3_video0, "run", lambda *a, **k: reached.__setitem__("old", True) or 0)
    monkeypatch.setattr(deadman, "install", lambda *a, **k: None)

    rc = sgl.n3_stream_mode([sgl.N3_STREAM_FLAG, "%s=01.00.1100" % sgl.N3_FW_FLAG])
    assert rc == 1
    assert reached == {"transport": False, "old": False, "dev": False}   # nothing was touched on the wrong firmware


def test_stop_still_uses_the_undo_path(monkeypatch):
    seen = {}
    monkeypatch.setattr(n3_adb, "run", lambda log=None, stop=False, **k: seen.update(stop=stop) or 0)
    monkeypatch.setattr(n3_transport, "run_screen", _no_old_path)
    rc = sgl.n3_stream_mode([sgl.N3_STREAM_FLAG, "--stop"])
    assert rc == 0 and seen.get("stop") is True


def test_button_installs_the_deadman_and_forwards_its_timeout(monkeypatch):
    """The console-close dead man is installed before the chain runs, and its request_stop forwards
    the timeout to the emergency restore (DJI screen back if the window closes mid-stream)."""
    _pass_preflight(monkeypatch)
    seen = {}
    monkeypatch.setattr(n3_transport, "run_screen", lambda **k: 0)
    monkeypatch.setattr(deadman, "install", lambda *a, **kw: seen.update(kw))
    monkeypatch.setattr(_FakeDev, "emergency_restore", lambda self, timeout: seen.update(emergency_timeout=timeout),
                        raising=False)
    sgl.n3_stream_mode([sgl.N3_STREAM_FLAG, "%s=01.00.0900" % sgl.N3_FW_FLAG])
    assert "request_stop" in seen
    seen["request_stop"](None, timeout=2.5)
    assert seen.get("emergency_timeout") == 2.5


def test_button_passes_the_encoder_choice_through(monkeypatch):
    _pass_preflight(monkeypatch)
    got = {}
    monkeypatch.setattr(n3_transport, "run_screen",
                        lambda firmware=None, encoder=None, log=None, dev=None, monitor=None: got.update(encoder=encoder) or 0)
    monkeypatch.setattr(deadman, "install", lambda *a, **k: None)
    base = [sgl.N3_STREAM_FLAG, "%s=01.00.0900" % sgl.N3_FW_FLAG]
    sgl.n3_stream_mode(base)
    assert got.get("encoder") is None                      # default: the chain picks the encoder
    sgl.n3_stream_mode(base + ["%s=qsv-zc" % sgl.N3_ENCODER_FLAG])
    assert got.get("encoder") == "qsv-zc"                  # an explicit choice is honoured


def test_button_passes_the_monitor_and_writes_the_pc_into_the_log(monkeypatch):
    _pass_preflight(monkeypatch)
    got, logged = [], []
    monkeypatch.setattr(n3_transport, "run_screen", lambda **k: got.append(k["monitor"]) or 0)
    monkeypatch.setattr(deadman, "install", lambda *a, **k: None)
    monkeypatch.setattr(sgl, "log_only", logged.append)
    base = [sgl.N3_STREAM_FLAG, "%s=01.00.0900" % sgl.N3_FW_FLAG]
    sgl.n3_stream_mode(base)
    sgl.n3_stream_mode(base + ["--monitor=1"])
    sgl.n3_stream_mode(base + ["--monitor", "2"])
    assert got == [None, "1", "2"] and "Graphics: a card" in logged       # B-127: the N3 reports named no graphics card


def test_button_refuses_an_unknown_encoder_before_any_device(monkeypatch):
    reached = {"t": False, "dev": False}
    monkeypatch.setattr(n3_transport, "RealN3Device",
                        lambda *a, **k: reached.__setitem__("dev", True) or _FakeDev())
    monkeypatch.setattr(n3_transport, "run_screen", lambda **k: reached.__setitem__("t", True) or 0)
    monkeypatch.setattr(deadman, "install", lambda *a, **k: None)
    rc = sgl.n3_stream_mode([sgl.N3_STREAM_FLAG, "%s=01.00.0900" % sgl.N3_FW_FLAG, "%s=bogus" % sgl.N3_ENCODER_FLAG])
    assert rc == 1 and reached == {"t": False, "dev": False}


def test_adapter_on_stop_is_exception_safe():
    """on_stop must never raise: the DJI-screen restore in n3_screen already ran over USB adb, and
    the session-only sys.usb.config change is cleared by a reboot, so on_stop has nothing to undo."""
    dev = n3_transport.RealN3Device(firmware="01.00.0900", log=lambda *_: None)
    assert dev.on_stop() is None   # safe no-op, raises nothing


def test_adapter_run_screen_uses_usb_adb_and_restores_on_stop(monkeypatch):
    """n3_transport.run_screen builds the chain in usb-adb (D1 default, no address step for video) and
    calls the device's on_stop in its finally (the chain's restore_stock_ui brings the DJI screen back)."""
    events = []

    class FakeScreen:
        def __init__(self, dev, cfg, log=None):
            events.append(("cfg", cfg.transport))
            self._dev = dev

        def run(self, *a, **k):
            events.append(("run", True))
            return 0

    monkeypatch.setattr(n3_transport.n3_screen, "N3Screen", FakeScreen)
    monkeypatch.setattr(n3_transport.RealN3Device, "on_stop", lambda self: events.append(("on_stop", True)))
    rc = n3_transport.run_screen(firmware="01.00.0900", log=lambda *_: None)
    assert rc == 0
    assert ("cfg", "usb-adb") in events and ("run", True) in events and ("on_stop", True) in events
