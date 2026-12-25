"""Lane 182-b006 follow-up: the window shows the bitrate NVENC really gets under the per-fps cap.

At 50 or 60 fps the sender gives NVENC at most ENCODER_MBIT_PER_FPS Mbit/s per picture a second (50 fps -> 40,
60 fps -> 48) and the run log says so (`encoder bitrate 40 Mbit/s (set 50, capped for 50 fps)`). The window showed
the set 50 Mbit/s and a buffer of 143.8 ms counted at 50, while the log said 180 ms at 40. Users send screenshots of
this window with fps complaints, so the Quality rows and Details > Current settings show "40 Mbit/s (set 50)" and the
buffer milliseconds of the encoder's bitrate. No ffmpeg is started here.
"""
import json
import os
import re
from types import SimpleNamespace

import pytest

import eyepiece_pc
from gui import home, stream

UI = os.path.join(os.path.dirname(__file__), '..', 'gui', 'ui')
LANGS = sorted(f[:-5] for f in os.listdir(os.path.join(UI, 'i18n')) if f.endswith('.json'))


def _plan(fps, mbit, enc='h264_nvenc'):
    return SimpleNamespace(preset='fps', fps=fps, mbit=mbit, vbv_frames=2, vbv_frames_set=False,
                           pipelines=[SimpleNamespace(encoder=enc)], encoder_preset={}, source='static')


def _events():
    ev = stream.Events.__new__(stream.Events)
    ev._now, ev._change, ev._buffer_for, ev._steps = dict.fromkeys(stream.SETTINGS_KEYS), None, None, stream.STEPS
    sent = []
    ev._emit = lambda name, payload: sent.append(payload)
    return ev, sent


def _log(mbit, fps):
    """(rate line, Mbit/s, ms) the run log says at this encoder start: `encoder bitrate` and `encoder buffer`."""
    buf = eyepiece_pc.encoder_buffer_line(mbit, fps, 'h264_nvenc')
    m = re.match(r'encoder buffer (\d+) ms = \d+ bytes \(\d+ bits\) at ([\d.]+) Mbit/s', buf)
    return eyepiece_pc.encoder_bitrate_line(mbit, fps, 'h264_nvenc'), float(m.group(2)), float(m.group(1))


def test_quality_row_at_50_fps_50_mbit_shows_the_encoders_40_and_the_logs_buffer():
    r = home.plan_row(_plan(50, 50.0))
    rate, log_mbit, log_ms = _log(50.0, 50)
    assert rate == 'encoder bitrate 40 Mbit/s (set 50, capped for 50 fps)'
    assert r['mbit'] == 50.0 and r['encoder_mbit'] == log_mbit == 40.0
    assert r['vbv_ms'] == 179.7 and round(r['vbv_ms']) == log_ms == 180 and r['vbv_cut'] is True   # was 143.8


def test_quality_row_at_60_fps_60_mbit_shows_48():
    r = home.plan_row(_plan(60, 60.0))
    assert r['encoder_mbit'] == _log(60.0, 60)[1] == 48.0
    assert round(r['vbv_ms']) == _log(60.0, 60)[2]


def test_quality_row_at_100_fps_50_mbit_is_not_cut():
    r = home.plan_row(_plan(100, 50.0))
    assert eyepiece_pc.encoder_bitrate_line(50.0, 100, 'h264_nvenc') is None
    assert (r['encoder_mbit'], r['vbv_ms'], r['vbv_cut']) == (None, 151.0, True)


@pytest.mark.parametrize('enc', ['libx264', 'h264_qsv', 'h264_amf'])
def test_quality_row_other_encoders_keep_the_set_bitrate(enc):
    assert home.plan_row(_plan(50, 50.0, enc))['encoder_mbit'] is None


def test_running_window_says_40_set_50_then_nothing_after_a_step_to_100_fps():
    ev, sent = _events()
    ev.plan_settings(_plan(50, 50.0), 'ddagrab', 'h264_nvenc', 50, 50.0)
    s = sent[-1]
    assert (s['mbit'], s['encoder_mbit'], s['vbv_ms'], s['vbv_cut']) == (50.0, 40.0, 179.7, True)
    ev._settings({'why': 'step_up'}, fps=100, mbit=50.0)
    s = sent[-1]
    assert (s['mbit'], s['encoder_mbit'], s['vbv_ms']) == (50.0, None, 151.0)


def test_running_window_counts_at_the_running_rate_not_the_plans():
    ev, sent = _events()
    ev.plan_settings(_plan(100, 50.0), 'ddagrab', 'h264_nvenc', 50, 50.0)    # plan 100 fps, encoder opened at 50
    assert (sent[-1]['encoder_mbit'], sent[-1]['vbv_ms']) == (40.0, 179.7)


def test_tuning_line_alone_gives_the_encoders_bitrate():
    ev, sent = _events()
    assert ev.settings_line('Automatic tuning: fps preset, 50 fps 50 Mbit/s, first try h264_nvenc (graphics card)')
    assert (sent[-1]['mbit'], sent[-1]['encoder_mbit']) == (50.0, 40.0)


def test_bridge_never_shows_a_cut():
    ev, sent = _events()
    ev._steps = stream.BRIDGE_STEPS
    ev._settings(fps=50, mbit=50.0, encoder='h264_nvenc')
    assert sent[-1]['encoder_mbit'] is None


@pytest.mark.parametrize('lang', LANGS)
def test_capped_string_in_every_language(lang):
    with open(os.path.join(UI, 'i18n', lang + '.json'), encoding='utf-8') as f:
        t = json.load(f)
    s = t['picture.part_mbit_capped']
    assert '{n}' in s and '{set}' in s and s.startswith(t['picture.part_mbit'])


def test_fourteen_languages():
    assert len(LANGS) == 16, LANGS


def test_screens_show_the_encoders_bitrate():
    for name, var in (('home.html', 's.encoder_mbit'), ('picture.html', 'r.encoder_mbit')):
        with open(os.path.join(UI, 'screens', name), encoding='utf-8') as f:
            text = f.read()
        assert 'picture.part_mbit_capped' in text and var in text, name
