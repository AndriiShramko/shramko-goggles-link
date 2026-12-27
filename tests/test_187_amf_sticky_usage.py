"""Lane 187-small (finding 2): on an older AMD card that refused `-usage ultralowlatency` and streams on
gdigrab + lowlatency (ddagrab fails), the 60 s background re-test of ddagrab must not write ultralowlatency back over
the running session's lowlatency; a capture restart then goes straight to the working path.

A stand-in for ffmpeg answers the encoder tests; no card, no screen capture, no goggles.
"""
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'eyepiece-pc'))

import eyepiece_pc as ep  # noqa: E402
from h264_test_stream import WITH_AUD  # noqa: E402


def test_the_background_retest_keeps_the_running_sessions_usage(monkeypatch):
    ep.AMF_USAGE[0] = 'ultralowlatency'

    def run(cmd, **kw):
        word = cmd[cmd.index('-usage') + 1] if '-usage' in cmd else None
        ok = word == 'lowlatency' and not any('ddagrab' in str(c) for c in cmd)      # only gdigrab + lowlatency works
        return subprocess.CompletedProcess(cmd, 0 if ok else 1, WITH_AUD if ok else b'',
                                           b'' if ok else b'Encoder initialization failed with error 3')
    monkeypatch.setattr(ep.subprocess, 'run', run)
    ok, _ = ep.probe('ffmpeg', 'desktop', 'gdigrab', 'h264_amf', 100, 0)
    assert ok                                                # the card settled on lowlatency for the session

    def usage():
        cmd = ep.encoder_command('ffmpeg', 'desktop', 100, 40, 0, 1, encoder='h264_amf', capture='gdigrab')
        return cmd[cmd.index('-usage') + 1]
    before = usage()
    better = ep.BetterCapture('ffmpeg', 'desktop', 0, ['h264_amf'], every_s=0.01).start()
    time.sleep(0.5)                                          # the background re-test of ddagrab runs many times
    better.close()
    better.thread.join(5)
    after = usage()
    ep.AMF_USAGE[0] = 'ultralowlatency'                      # leave nothing for the other tests
    assert before == 'lowlatency' and after == 'lowlatency', 'a restart would ask for %s' % after
