"""Lane u164-vbv m1 (review 34): the window shows the buffer the encoder really uses (250 ms), not the preset's pictures."""
import json
import os
from types import SimpleNamespace

import pytest

import eyepiece_pc
from gui import home

UI = os.path.join(os.path.dirname(__file__), '..', 'gui', 'ui')


def _plan(frames_set=False, enc='h264_nvenc', frames=2):
    pipe = SimpleNamespace(encoder=enc)
    return SimpleNamespace(preset='latency', fps=100, mbit=30.0, vbv_frames=frames, vbv_frames_set=frames_set,
                           pipelines=[pipe], encoder_preset={}, source='static')


def test_row_shows_250_ms_when_the_encoder_uses_the_default():
    r = home.plan_row(_plan())
    assert r['vbv_ms'] == eyepiece_pc.VBV_DEFAULT_MS == 250.0


@pytest.mark.parametrize('enc', ['h264_amf', 'h264_videotoolbox', 'h264_vaapi'])
def test_row_keeps_pictures_where_the_encoder_has_the_old_buffer_or_none(enc):
    assert home.plan_row(_plan(enc=enc))['vbv_ms'] is None


def test_row_shows_the_users_pictures_when_chosen():
    r = home.plan_row(_plan(frames_set=True, frames=1))
    assert r['vbv_ms'] is None and r['vbv_frames'] == 1


@pytest.mark.parametrize('lang', ['en', 'pl', 'ru', 'tr', 'uk'])
def test_new_strings_in_every_language(lang):
    with open(os.path.join(UI, 'i18n', lang + '.json'), encoding='utf-8') as f:
        t = json.load(f)
    assert '{n}' in t['picture.part_buffer_ms'] and '{n}' in t['picture.part_ms']


def test_screens_read_vbv_ms_first():
    for name, needle in (('home.html', "s.vbv_ms"), ('picture.html', 'r.vbv_ms')):
        with open(os.path.join(UI, 'screens', name), encoding='utf-8') as f:
            assert needle in f.read()
