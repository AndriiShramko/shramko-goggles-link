"""#300: a GTX 1650 laptop has no NV_ENC_CAPS_SUPPORT_MULTIPLE_REF_FRAMES, so ffmpeg's nvenc.c refuses any -refs
but 0 with "Multiple reference frames are not supported by the device" and the program fell back to the processor.

The probe asks for -refs 1 first (the goggles' decoder wants one reference frame). Only on that exact message it
is retried once with -refs 0 (NVENC chooses the count itself; the reporter's stream still had one reference
frame), the answer is kept for the session, and it is logged. Cards that open with -refs 1 keep it.
"""
import sys
from pathlib import Path

import eyepiece_pc as ep
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

MULTI_REFS = (b'[h264_nvenc @ 000001] Multiple reference frames are not supported by the device\n'
              b'[vost#0:0/h264_nvenc @ 000002] [enc:h264_nvenc @ 000003] Error while opening encoder - maybe '
              b'incorrect parameters such as bit_rate, rate, width or height.\n')
OLD_DRIVER = (b'[h264_nvenc @ 000001] Driver does not support the required nvenc API version. Required: 13.1 '
              b'Found: 13.0\n'
              b'[h264_nvenc @ 000001] The minimum required Nvidia driver for nvenc is 610.00 or newer\n'
              b'[vost#0:0/h264_nvenc @ 000002] Error while opening encoder - maybe incorrect parameters.\n')


@pytest.fixture(autouse=True)
def fresh():
    ep.NVENC_REFS.clear()
    yield
    ep.NVENC_REFS.clear()


class _R:
    def __init__(self, code, err=b''):
        self.returncode, self.stderr = code, err


def _cmd(ffmpeg='ffmpeg', **kw):
    return ep.encoder_command(ffmpeg, 'test', 100, 20, 0, 1, frames=6, encoder='h264_nvenc', capture='test',
                              out='null', **kw)


def _refs(cmd):
    return cmd[cmd.index('-refs') + 1]


def test_the_session_asks_for_one_reference_frame_by_default():
    assert _refs(_cmd()) == '1'
    assert _refs(_cmd(nvenc_refs=0)) == '0'


def test_a_probe_retries_once_with_refs_0_only_on_that_exact_error(monkeypatch):
    runs = []

    def run(cmd, **k):
        runs.append(list(cmd))
        return _R(1, MULTI_REFS) if len(runs) == 1 else _R(0)

    monkeypatch.setattr(ep.subprocess, 'run', run)
    ok, why = ep._probe_run(_cmd())
    assert ok and ep.NVENC_REFS == {'ffmpeg': 0}
    assert [_refs(c) for c in runs] == ['1', '0']
    assert 'NVENC' in why and 'Multiple reference frames' not in why     # the note is logged, the error is not kept
    assert _refs(_cmd()) == '0'                                          # the session uses the answer too
    assert _refs(ep.encoder_command('other-ffmpeg', 'test', 100, 20, 0, 1, encoder='h264_nvenc',
                                    capture='test')) == '1'             # per ffmpeg, as QSV_LOW_POWER


def test_a_card_that_opens_with_one_reference_frame_keeps_it(monkeypatch):
    runs = []

    def run(cmd, **k):
        runs.append(list(cmd))
        return _R(0)

    monkeypatch.setattr(ep.subprocess, 'run', run)
    ok, why = ep._probe_run(_cmd())
    assert ok and why == '' and ep.NVENC_REFS == {} and len(runs) == 1


@pytest.mark.parametrize('err', [OLD_DRIVER, b'[h264_nvenc @ 0] OpenEncodeSessionEx failed: unsupported device (2)\n',
                                b''])
def test_another_error_is_not_retried(monkeypatch, err):
    runs = []

    def run(cmd, **k):
        runs.append(list(cmd))
        return _R(1, err)

    monkeypatch.setattr(ep.subprocess, 'run', run)
    ok, _why = ep._probe_run(_cmd())
    assert not ok and ep.NVENC_REFS == {} and len(runs) == 1


def test_a_failed_retry_is_not_remembered(monkeypatch):
    runs = []

    def run(cmd, **k):
        runs.append(list(cmd))
        return _R(1, MULTI_REFS) if len(runs) == 1 else _R(1, OLD_DRIVER)

    monkeypatch.setattr(ep.subprocess, 'run', run)
    ok, why = ep._probe_run(_cmd())
    assert not ok and ep.NVENC_REFS == {} and len(runs) == 2
    assert '610' in why                     # the retry's own reason is reported, not the multi-refs message


def _stream(monkeypatch, encoder):
    lines = []
    args = type('A', (), dict(fps=0, gpu_paths=None, recorder=None))()

    def session(*a):
        raise ep.GogglesLost('end of the test')
    monkeypatch.setattr(ep, 'session', session)
    monkeypatch.setattr(ep, 'park_if_stopping', lambda: None)
    with pytest.raises(Exception):                                          # noqa: B017 - the loop's only way out
        ep._stream_one(args, 'ffmpeg', 'ddagrab', encoder, dict(sent=0, shown=0, sessions=0), [], lines.append)
    return lines


def test_the_session_log_says_why_nvenc_picks_the_count(monkeypatch):
    ep.NVENC_REFS['ffmpeg'] = 0
    assert ep.NVENC_REFS_LINE in _stream(monkeypatch, 'h264_nvenc')
    assert not any('reference frames' in ln for ln in _stream(monkeypatch, 'libx264'))


def test_no_line_when_nvenc_keeps_one_reference_frame(monkeypatch):
    assert not any('reference frames' in ln for ln in _stream(monkeypatch, 'h264_nvenc'))
