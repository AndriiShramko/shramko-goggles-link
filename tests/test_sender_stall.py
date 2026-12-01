"""train-1 D1: the sender must not stall on ffmpeg's stderr, and a stall must be detected.

A fake receiver (TCP, reads and counts video messages) and a fake ffmpeg (tests/fake_ffmpeg_d1.py)
stand in for the goggles and the encoder; session() is the product's own.
"""
import socket
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import eyepiece_pc as ep_pc

FAKE = str(Path(__file__).resolve().parent / 'fake_ffmpeg_d1.py')


class Receiver:
    """Accepts one connection, counts bytes after the stream header, closes after `life_s`."""

    def __init__(self, life_s):
        self.srv = socket.socket()
        self.srv.bind(('127.0.0.1', 0))
        self.srv.listen(1)
        self.port = self.srv.getsockname()[1]
        self.life_s = life_s
        self.bytes = 0
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self):
        conn, _ = self.srv.accept()
        conn.settimeout(0.2)
        end = time.monotonic() + self.life_s
        while time.monotonic() < end:
            try:
                b = conn.recv(1 << 16)
            except socket.timeout:
                continue
            except OSError:
                break
            if not b:
                break
            self.bytes += len(b)
        conn.shutdown(socket.SHUT_RDWR)
        conn.close()
        self.srv.close()


def run_session(monkeypatch, mode, life_s):
    monkeypatch.setattr(ep_pc, 'encoder_command', lambda *a, **k: [sys.executable, FAKE, mode])
    rx = Receiver(life_s)
    lines = []
    args = SimpleNamespace(source='desktop', mbit=40, display=0, keyframe_seconds=1, frames=0,
                           host='127.0.0.1', port=rx.port, headtrack=False, opentrack_port=0,
                           blind_seconds=1e9, on_stats=lines.append, on_goggles_log=lambda s: None,
                           on_picture=lambda *a: None)
    t0 = time.monotonic()
    r = ep_pc.session(args, 'ffmpeg', 'ddagrab', 'h264_nvenc', 100)
    return r, lines, time.monotonic() - t0, rx


def test_noisy_stderr_does_not_stop_the_picture(monkeypatch):
    # 100 AU/s with a 120-byte stderr line each fills a 4 KB pipe in ~0.35 s if nobody reads it
    r, lines, took, rx = run_session(monkeypatch, 'noisy', 3.0)
    assert r['sent'] >= 200, (r, lines[-3:])
    assert 'encoder stalled' not in r['err']


def test_stall_is_detected_and_pipeline_restarted(monkeypatch):
    monkeypatch.setattr(ep_pc, 'STALL_S', 1.0)
    r, lines, took, rx = run_session(monkeypatch, 'stall', 8.0)
    assert r['reason'] == 'restart', r
    assert r['err'].startswith('encoder stalled'), r
    assert took < 4.0, took
    assert any('encoder stalled: no picture from ffmpeg' in ln for ln in lines), lines


def test_encoder_command_uses_vfr_not_passthrough():
    cmd = ep_pc.encoder_command('ffmpeg', 'desktop', 100, 40, 0, 1)
    k = cmd.index('-fps_mode')
    assert cmd[k + 1] == 'vfr'
    assert 'passthrough' not in cmd and '-r' not in cmd
