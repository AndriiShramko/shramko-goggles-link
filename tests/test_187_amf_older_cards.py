"""Lane 187-small, item 11, Goggles 3 route: an AMD card that refuses `-usage ultralowlatency` (Radeon RX 580:
OpenN3Display issue #13) is tried once more with `-usage lowlatency`, and the session then uses the word that encoded.

A stand-in for ffmpeg answers the encoder tests; no card, no screen capture, no goggles.
"""
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'eyepiece-pc'))

import eyepiece_pc as ep_pc  # noqa: E402
from h264_test_stream import WITH_AUD  # noqa: E402

REFUSED = b'[h264_amf @ 000001f0a1b2c3d4] encoder->Init() failed with error 3\n'
NO_DLL = b'[h264_amf @ 000001f0a1b2c3d4] DLL amfrt64.dll failed to open\n'


@pytest.fixture(autouse=True)
def fresh():
    """Every test starts like a new process and leaves nothing for the others."""
    usage = getattr(ep_pc, 'AMF_USAGE', ['ultralowlatency'])       # getattr: the negative control runs on the old code
    usage[0] = 'ultralowlatency'
    yield
    usage[0] = 'ultralowlatency'


def card(monkeypatch, takes, stderr=REFUSED):
    """An AMD card whose encoder opens only with the usage words in `takes`; the list of words it was asked for."""
    asked = []

    def run(cmd, **kw):
        word = cmd[cmd.index('-usage') + 1] if '-usage' in cmd else None
        asked.append(word)
        if takes == 'hangs':
            raise subprocess.TimeoutExpired(cmd, 25)
        ok = word in takes
        return subprocess.CompletedProcess(cmd, 0 if ok else 1, WITH_AUD if ok else b'', b'' if ok else stderr)
    monkeypatch.setattr(ep_pc.subprocess, 'run', run)
    return asked


def session():
    return ep_pc.encoder_command('ffmpeg', 'desktop', 100, 40, 0, 1, encoder='h264_amf', capture='ddagrab')


@pytest.mark.parametrize('capture', ['ddagrab', 'gdigrab'])
def test_a_card_that_refuses_the_first_word_encodes_with_the_second(monkeypatch, capture):
    asked = card(monkeypatch, ('lowlatency',))
    assert ep_pc.probe('ffmpeg', 'desktop', capture, 'h264_amf', 100, 0) == (True, '')
    assert asked == ['ultralowlatency', 'lowlatency']
    cmd = session()
    assert cmd[cmd.index('-usage') + 1] == 'lowlatency' and cmd[cmd.index('-bf') + 1] == '0'
    assert 'format=nv12' in ' '.join(cmd)                                # the processor makes the NV12 picture
    assert ep_pc.encoder_words('h264_amf') == 'lowlatency speed'         # the window shows the word that is used


def test_a_card_that_takes_the_first_word_is_not_changed(monkeypatch):
    before = session()
    asked = card(monkeypatch, ('ultralowlatency', 'lowlatency'))
    assert ep_pc.probe('ffmpeg', 'desktop', 'ddagrab', 'h264_amf', 100, 0)[0]
    assert asked == ['ultralowlatency'] and session() == before
    assert before[before.index('-usage') + 1] == 'ultralowlatency'


@pytest.mark.parametrize('takes, stderr, words', [
    ((), REFUSED, ['ultralowlatency', 'lowlatency']),                    # no word helps: the first error is told
    ((), NO_DLL, ['ultralowlatency']),                                   # no AMD driver: no second test
    ('hangs', REFUSED, ['ultralowlatency'])])
def test_a_failed_card_leaves_the_usual_word(monkeypatch, takes, stderr, words):
    asked = card(monkeypatch, takes, stderr)
    ok, err = ep_pc.probe('ffmpeg', 'desktop', 'ddagrab', 'h264_amf', 100, 0)
    assert not ok and err and asked == words
    assert ep_pc.encoder_words('h264_amf') == 'ultralowlatency speed'


def test_the_other_encoders_are_tested_once_as_before(monkeypatch):
    asked = card(monkeypatch, ())
    assert not ep_pc.probe('ffmpeg', 'desktop', 'ddagrab', 'libx264', 100, 0)[0]
    assert asked == [None]
