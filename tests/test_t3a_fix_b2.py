"""Fix of review B r2 of lane t3-a-web360 (lead 20): a run without --web360 is 1.4.0; the console close sends the
goggles' stop request first and the display restore still completes.

Fake ffmpeg (subprocess.run), fake user32 / console, stand-in sessions only: no ffmpeg against the screen, no mode
change, no adb, no goggles. Not confirmed on goggles.
"""
import os
import subprocess
import sys
from types import SimpleNamespace

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'eyepiece-pc'))
sys.path.insert(0, os.path.join(ROOT, 'orchestrator'))
import eyepiece_pc as ep_pc  # noqa: E402

D1 = '\\\\.\\DISPLAY1'
MON = ep_pc.DdaOutput(0, name=D1)


class FakeFfmpeg:
    """subprocess.run stand-in: the worst case for N1 (a card where scale_d3d11 with the right option names
    opens), 1.4.0's option name `w=` refused as ffmpeg 9.1 does, every other command encodes its 6 frames."""

    def __init__(self, screen=(3840, 2160)):
        self.screen, self.cmds = screen, []

    def __call__(self, cmd, **kw):
        line = ' '.join(str(c) for c in cmd)
        self.cmds.append(line)
        err = 'Opened dxgi output 0 with dimensions %dx%d\n' % self.screen
        if 'scale_d3d11=w=' in line:
            return SimpleNamespace(returncode=1, stdout=b'', stderr=(err + "Option 'w' not found\n").encode())
        return SimpleNamespace(returncode=0, stdout=b'', stderr=err.encode())


def _ladder(mod, encoder, display, fake, monkeypatch):
    monkeypatch.setattr(subprocess, 'run', fake)
    monkeypatch.setattr(mod, '_adapter_names', lambda: [])
    gpu_paths = set()
    got = next(mod.working_pipelines('ffmpeg', 'desktop', display, want_encoder=encoder, log=lambda s: None,
                                     failed={}, gpu_paths=gpu_paths))
    return got, gpu_paths


# ---- item 1 (N1): no scale_d3d11 chain outside --web360; inside it only the no-resize chain ----------------------

@pytest.mark.parametrize('encoder', ['h264_nvenc', 'h264_amf'])
def test_outside_web360_no_scale_d3d11_command_is_ever_run(monkeypatch, encoder):
    monkeypatch.setattr(ep_pc, '_WEB360_RUN', [False])
    fake = FakeFfmpeg()
    got, gpu_paths = _ladder(ep_pc, encoder, MON, fake, monkeypatch)
    assert got == ('ddagrab', encoder) and encoder not in gpu_paths
    assert not [c for c in fake.cmds if 'scale_d3d11' in c], 'a run without --web360 probed scale_d3d11'


@pytest.mark.parametrize('encoder', ['h264_nvenc', 'h264_amf'])
def test_inside_web360_the_scale_chain_is_off_on_a_screen_that_is_not_1080p(monkeypatch, encoder):
    monkeypatch.setattr(ep_pc, '_WEB360_RUN', [True])
    monkeypatch.setattr(ep_pc, 'display_mode', lambda display: (3840, 2160, 30))
    fake = FakeFfmpeg()
    got, gpu_paths = _ladder(ep_pc, encoder, MON, fake, monkeypatch)
    assert got == ('ddagrab', encoder) and encoder not in gpu_paths      # the copy path
    assert not [c for c in fake.cmds if 'scale_d3d11' in c]


def test_inside_web360_nvenc_on_a_1080p_screen_takes_the_no_resize_chain_only(monkeypatch):
    monkeypatch.setattr(ep_pc, '_WEB360_RUN', [True])
    monkeypatch.setattr(ep_pc, 'display_mode', lambda display: (1920, 1080, 60))
    fake = FakeFfmpeg(screen=(1920, 1080))
    got, gpu_paths = _ladder(ep_pc, 'h264_nvenc', MON, fake, monkeypatch)
    assert got == ('ddagrab', 'h264_nvenc') and 'h264_nvenc' in gpu_paths
    assert not [c for c in fake.cmds if 'scale_d3d11' in c]
    assert [c for c in fake.cmds if 'null[v]' in c], 'the no-resize probe did not run'
