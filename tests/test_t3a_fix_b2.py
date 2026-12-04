"""Fix of review B r2 of lane t3-a-web360 (lead 20): a run without --web360 is 1.4.0; the console close sends the
goggles' stop request first and the display restore still completes.

Fake ffmpeg (subprocess.run), fake user32 / console, stand-in sessions only: no ffmpeg against the screen, no mode
change, no adb, no goggles. Not confirmed on goggles.
"""
import os
import subprocess
import sys
import types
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


# ---- item 2: without --web360 the ladder, the commands, the restarts and the start-up are 1.4.0's -------------
# The 1.4.0 code is imported from git (`git show v1.4.0:eyepiece-pc/eyepiece_pc.py`) into a temporary module next
# to today's helper modules; nothing is pinned by hand.

@pytest.fixture(scope='module')
def ep140():
    text = subprocess.check_output(['git', '-C', ROOT, 'show', 'v1.4.0:eyepiece-pc/eyepiece_pc.py'])
    mod = types.ModuleType('ep140_released')
    mod.__file__ = os.path.join(ROOT, 'eyepiece-pc', 'ep140_released.py')
    exec(compile(text, mod.__file__, 'exec'), mod.__dict__)
    return mod


PCS = {'NVIDIA': ['NVIDIA GeForce RTX 4090'], 'Intel': ['Intel(R) UHD Graphics 770'],
       'AMD': ['AMD Radeon RX 7800 XT']}


@pytest.mark.parametrize('pc', sorted(PCS))
def test_without_web360_the_ladder_and_its_commands_are_those_of_1_4_0(monkeypatch, ep140, pc):
    monkeypatch.setattr(ep_pc, '_WEB360_RUN', [False])
    walks = {}
    for name, mod in (('1.4.0', ep140), ('now', ep_pc)):
        fake = FakeFfmpeg(screen=(2560, 1440))
        monkeypatch.setattr(subprocess, 'run', fake)
        monkeypatch.setattr(mod, '_adapter_names', lambda: PCS[pc])
        gpu_paths = set()
        got = list(mod.working_pipelines('ffmpeg', 'desktop', 0, log=lambda s: None, failed={}, gpu_paths=gpu_paths))
        session_cmds = [mod.encoder_command('ffmpeg', 'desktop', 100, 20, 0, 1, encoder=enc, capture=cap,
                                            gpu_path=cap == 'ddagrab' and enc in gpu_paths, stamp_epoch=1)
                        for cap, enc in got]
        walks[name] = got, gpu_paths, fake.cmds, session_cmds
    old, now = walks['1.4.0'], walks['now']
    assert old[0] and old[3] and (pc == 'Intel' or any('scale_d3d11=w=' in c for c in old[2]))   # the walk ran
    assert now[0] == old[0] and now[1] == old[1]                   # same pipelines, same GPU paths
    assert now[3] == old[3]                                        # same session commands, byte for byte
    # the probes: 1.4.0 also ran the nvenc/amf scale_d3d11 probe, which always failed on the option name `w=`;
    # that one is not run any more; every other probe command is the same, in the same order
    assert now[2] == [c for c in old[2] if 'scale_d3d11=w=' not in c]


def _quick_fail_walk(mod, monkeypatch, encoder, web360):
    calls = []

    def session(args, ffmpeg, capture, enc, fps):
        calls.append(enc in args.gpu_paths)
        return {'reason': 'ended', 'sent': 2, 'shown': 0, 'err': 'Error while filtering', 'goggles_log': []}
    monkeypatch.setattr(mod, 'session', session)
    monkeypatch.setattr(mod.time, 'sleep', lambda s: None)
    args = SimpleNamespace(fps=0, frames=0, gpu_paths={encoder}, play360=None, web360=web360)
    lines = []
    total = dict(sent=0, shown=0, sessions=0)
    better = mod._stream_one(args, 'ffmpeg', 'ddagrab', encoder, total, [], lines.append)
    return better, calls, args.gpu_paths, lines


def test_without_web360_three_quick_qsv_fails_go_to_the_next_encoder_as_in_1_4_0(monkeypatch, ep140):
    old = _quick_fail_walk(ep140, monkeypatch, 'h264_qsv', None)
    now = _quick_fail_walk(ep_pc, monkeypatch, 'h264_qsv', None)
    assert old[1] == [True, True, True]
    assert now[:3] == old[:3] and now[3] == old[3], 'a run without --web360 restarts differently from 1.4.0'


def test_without_web360_no_ffmpeg_help_check_and_no_hand_over_line(monkeypatch):
    def no_run(cmd, **kw):
        raise AssertionError('ffmpeg -h full was run outside --web360')
    monkeypatch.setattr(subprocess, 'run', no_run)
    monkeypatch.setattr(ep_pc, '_SIZE_SUPPORT', {})
    for enc in ('h264_nvenc', 'h264_qsv', 'h264_amf', 'libx264'):
        assert ep_pc.sized_cut_possible(SimpleNamespace(web360=None), 'ffmpeg', enc, 'annexb') == (False, '')
    # inside --web360 the check runs once and an unchecked build says so in one line
    monkeypatch.setattr(subprocess, 'run', lambda cmd, **kw: SimpleNamespace(
        returncode=0, stdout=b'-stats_enc_post_fmt', stderr=b'ffmpeg version 7.0-other'))
    sized, line = ep_pc.sized_cut_possible(SimpleNamespace(web360='deovr'), 'ffmpeg', 'h264_nvenc', 'annexb')
    assert not sized and line.startswith('Picture hand-over') and '7.0-other' in line
