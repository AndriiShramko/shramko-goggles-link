"""Adversary (intake stage 4) for TN000 #159: the send loop's guards now run during IDR waits and pauses.

Not for upstream. session() is the product's own; ffmpeg is a fake that writes H.264-shaped AUs.
"""
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import eyepiece_pc as ep_pc
import gpu_probe
from test_resume_after_pause import DARK, Pause, Receiver

FAKE = str(Path(__file__).resolve().parent / 'adv_fake_ffmpeg.py')


class Plan:
    """Stand-in plan: never steps; records what the session showed it."""

    def __init__(self):
        self.asked = []

    def step_down(self, stats):
        self.asked.append(bool(stats.get('paused')))
        return None

    def step_up(self, stats):
        return None


def _session(monkeypatch, rate, gop, fps, pause, life_s, plan=None):
    monkeypatch.setattr(ep_pc, 'encoder_command', lambda *a, **k: [sys.executable, FAKE, str(rate), str(gop)])
    rx = Receiver(life_s)
    lines = []
    args = SimpleNamespace(source='desktop', mbit=40, display=0, keyframe_seconds=1, frames=0,
                           host='127.0.0.1', port=rx.port, headtrack=False, opentrack_port=0,
                           blind_seconds=1e9, on_stats=lines.append, on_goggles_log=lambda s: None,
                           on_picture=lambda *a: None, health_monitor=pause, pause_frame=DARK)
    if plan is not None:
        args.plan = plan
    r = ep_pc.session(args, 'ffmpeg', 'ddagrab', 'h264_nvenc', fps)
    return r, lines, rx


def test_slow_capture_resume_after_pause_does_not_restart(monkeypatch):
    """FINDING (minor): the capture delivers 15 of 60 fps (gdigrab / an overloaded copy path). The GOP is
    counted in frames (-g fps*keyframe_s), so a keyframe comes every 4 s of wall time. After a 0.5 s health
    pause main waits in get() until that keyframe and the same session goes on (train-1 D6). With the
    deadline get() the loop reaches fq.need_restart() 2 s after the pause and restarts the pipeline."""
    pause = Pause(0.5, 1.0)
    r, lines, rx = _session(monkeypatch, rate=15, gop=60, fps=60, pause=pause, life_s=6.0)
    assert not any('no keyframe after' in ln for ln in lines), [ln for ln in lines if 'restart' in ln]
    assert r['reason'] != 'restart', r['reason']


def test_normal_gop_pause_runs_guards_without_a_restart(monkeypatch):
    """Analyst's minor A, the safe half: with a 1 s GOP (100 AU/s, IDR every 100) the guards and the plan
    check run during the pause and the IDR wait after it, and nothing restarts or steps."""
    pause, plan = Pause(1.5, 3.5), Plan()
    r, lines, rx = _session(monkeypatch, rate=100, gop=100, fps=100, pause=pause, life_s=7.0, plan=plan)
    bad = [ln for ln in lines if 'restart' in ln or 'pile-up' in ln or 'over the goggles' in ln or 'step-' in ln]
    assert not bad, bad
    assert r['reason'] != 'restart', r
    assert r['seconds'] >= 6.5, r['seconds']
    assert True in plan.asked                       # asked while paused (autotune skips a paused window)
    after = [k for t, k in rx.msgs if pause.ended_at is not None and t > pause.ended_at]
    assert after and after[0] == 'key', after[:3]   # first picture after the pause is a keyframe


def test_qsv_low_power_probe_timeout_keeps_qsv(monkeypatch):
    """FINDING (minor): on an iGPU where the -low_power 1 run hangs (VDEnc/HuC driver fault) but the plain
    run works, main keeps h264_qsv; the PR declares QSV broken without trying the plain command."""
    def fake_run(cmd, **kw):
        if '-low_power' in cmd:
            raise subprocess.TimeoutExpired(cmd, 25)
        return SimpleNamespace(returncode=0, stdout=b'', stderr=b'')
    monkeypatch.setattr(ep_pc.subprocess, 'run', fake_run)
    ok, err = ep_pc.probe('ffmpeg', 'desktop', 'ddagrab', 'h264_qsv', 60, 0)
    assert ok, err


def test_temp_cache_stops_polling_nvml_when_nobody_asks():
    """FINDING (minor): after the first NVENC session the cache thread calls nvmlInit/Shutdown every 3 s
    for the life of the process (GUI idle between sessions; on an Optimus laptop NVML wakes the dGPU)."""
    calls = []
    cache = gpu_probe.TempCache(read=lambda: calls.append(1) or {'gpu0': 50}, period_s=0.02, max_age_s=0.1)
    cache.get()
    time.sleep(0.5)                                 # nobody asks for 5 x max_age_s
    n = len(calls)
    time.sleep(0.3)
    assert len(calls) - n <= 1, len(calls) - n
