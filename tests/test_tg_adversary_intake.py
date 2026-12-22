"""PR #155 (--tinkerglass) stage 4, goggles-safety adversary (lead 36, 07.12). Fakes only: no USB, no adb, no goggles.

Each test fails on intake/pr-155 3a140eb and names the defect it proves:
- A1 (blocker, brief rule): --tinkerglass next to --scan-report / --uninstall is dropped silently and the run takes the
  service-mode path (adb, DUML 0x64 on a stock Goggles 3), while --tinkerglass promises "no service mode, no adb".
- A2 (major): --tinkerglass next to --experimental-bridge runs the Goggles 2 / Integra bridge path first (Windows).
- A3 (major): Launch pcdisplay -1 replace=True is sent before the video interface is known to be free; a busy video
  interface (the web app's PC Display panel) leaves a launched bridge with no client, and the round loop repeats it.
- A4 (minor): a control-1 client that close_control() retired reopens control 1 when a probe still holds it.
"""
import sys

import pytest

import goggles_link as gl
import tg_usb
from fake_tg_bridge import FakeControlPipe

import shramko_goggles_link as sl  # noqa: E402


class ServiceModePath(Exception):
    pass


@pytest.fixture
def launcher(monkeypatch):
    out, bridge_calls = [], []
    monkeypatch.setattr(sl, 'window_start', lambda argv: False)
    monkeypatch.setattr(sl, 'cli_console', lambda: None)
    # main's later steps on this PC (the analog lock file, the DJI Assistant gate, tuning): never real in this test
    monkeypatch.setattr(sl, 'take_analog_lock', lambda: None)
    monkeypatch.setattr(sl, 'assistant_gate', lambda *a, **k: None)
    monkeypatch.setattr(sl, 'sim_cap_leftover', lambda: None)
    monkeypatch.setattr(sl, 'tune_before_goggles', lambda options: options)
    monkeypatch.setattr(sl, 'start_gate', lambda argv: None)
    monkeypatch.setattr(sl, 'start_log', lambda: None)
    monkeypatch.setattr(sl, 'take_instance_guard', lambda argv: None)
    monkeypatch.setattr(sl, 'show_start_notice', lambda: out.append('notice'))
    monkeypatch.setattr(sl, 'feedback_start', lambda *a, **k: None)
    monkeypatch.setattr(sl, 'update_check_at_start', lambda argv: None)
    monkeypatch.setattr(sl, 'display_check_at_start', lambda argv: None)
    monkeypatch.setattr(sl, 'say', lambda text='', mark=True: out.append(text))
    monkeypatch.setattr(sl, 'log_only', lambda text='', mark=True: None)
    monkeypatch.setattr(sl, 'environment_report', lambda: '')
    monkeypatch.setattr(sl, 'quick_edit_off', lambda *a: None)
    monkeypatch.setattr(sl, 'bridge_import_stop', lambda: None)
    monkeypatch.setattr(sl, 'bridge_path', lambda argv: bridge_calls.append(list(argv)) or True)
    import deploy_goggles3 as deploy

    def service_mode(*a, **k):
        raise ServiceModePath('adb looked for: the Eyepiece / service-mode path')
    monkeypatch.setattr(deploy, 'find_adb', service_mode)
    monkeypatch.setattr(sl, 'reach_service_mode', service_mode)
    return out, bridge_calls


def _refused(argv, monkeypatch):
    monkeypatch.setattr(sys, 'argv', ['sgl'] + argv)
    with pytest.raises((SystemExit, sl.Fatal)) as e:
        sl.main()
    return str(e.value)


@pytest.mark.parametrize('tool', ['--scan-report', '--uninstall'])
def test_a1_tinkerglass_with_a_service_mode_tool_is_refused_not_dropped(monkeypatch, launcher, tool):
    """shramko_goggles_link.py:1717 + tinkerglass_mode.py:24,49-51: wanted() is False next to these tools, so the
    run goes on as if --tinkerglass was not given: deploy.Adb, reach_service_mode, service mode on stock goggles."""
    text = _refused(['--cli', '--tinkerglass', tool], monkeypatch)
    assert '--tinkerglass' in text


def test_a2_tinkerglass_with_the_bridge_flag_never_reaches_the_bridge_path(monkeypatch, launcher):
    """shramko_goggles_link.py:1662,1680-1683: bridge_run is decided without --tinkerglass, and bridge_path (DUML to a
    Goggles 2 / Integra) runs before tinkerglass_mode.wanted() is ever read."""
    monkeypatch.setattr(sl.os, 'name', 'nt')
    _, bridge_calls = launcher
    text = _refused(['--cli', '--tinkerglass', '--experimental-bridge'], monkeypatch)
    assert bridge_calls == []
    assert '--tinkerglass' in text


def test_a3_busy_video_interface_launches_nothing_on_the_goggles(monkeypatch):
    """goggles_link.py:383-385: control().launch(pcdisplay -1, replace=True) goes first, the video interface is opened
    after it; UsbBusy there (another PC app holds it) has already replaced whatever ran on the goggles."""
    monkeypatch.delenv('TG_PIPE_TCP', raising=False)
    launches = []

    class Control:
        def launch(self, entry, args=(), replace=True, ready_timeout_ms=0):
            launches.append((entry, tuple(args), replace))
            return {'pid': 7, 'ready': True, 'code': 'OK'}
    monkeypatch.setattr(gl, 'control', lambda: Control())

    def open_interface(protocol, device=None, **k):
        if protocol == tg_usb.PROTO_VIDEO:
            raise tg_usb.UsbBusy("the goggles' video interface is in use by another program (fake)")
        raise AssertionError('only the video interface is opened here')
    monkeypatch.setattr(tg_usb, 'open_interface', open_interface)
    with pytest.raises(OSError):
        gl.open_tinkerglass(log=lambda s='': None)
    assert launches == []


def test_a4_retired_control_client_does_not_reopen_control_1(monkeypatch):
    """goggles_link.py:192-196 with tinkerglass_mode.py:139,165: Health._scan keeps the client across reads; after
    close_control() (end of tinkerglass_rounds) its next read_file reconnects and holds control 1 again."""
    opens = []

    def opener():
        p = FakeControlPipe()
        opens.append(p)
        return p
    c = gl.ControlClient(opener=opener)
    monkeypatch.setitem(gl._CONTROL, 'client', c)
    c.status()
    assert len(opens) == 1
    gl.close_control()
    with pytest.raises(OSError):
        c.status()             # the late probe
    assert len(opens) == 1
