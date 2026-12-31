"""Lane 182-b006 (1.8.2): the window shows the encoder buffer as the largest picture's size, not as milliseconds.

The window said "picture buffer: 179.7 ms (cut ...)" at 50 fps / 50 Mbit/s and "250 ms" at Auto 100 fps / 30. The
owner read it as a 180 ms delay from game to goggles. It is none: it is the largest one picture may be (~0.9 MB),
counted as the time to send it at the bitrate, and the goggles decode pictures as they arrive over USB. The Quality
rows and Details > Current settings now say "largest picture: 878 KB (cut to the goggles' 1 MiB limit)"; the run log
keeps its ms and bytes. No ffmpeg, ffprobe or browser is started here (node only evaluates the screens' KB formula).
"""
import json
import os
import re
import shutil
import subprocess
from types import SimpleNamespace

import pytest

import eyepiece_pc
from gui import home, stream

UI = os.path.join(os.path.dirname(__file__), '..', 'gui', 'ui')
LANGS = sorted(f[:-5] for f in os.listdir(os.path.join(UI, 'i18n')) if f.endswith('.json'))
NEW_KEYS = ('picture.part_kb', 'picture.part_kb_cut', 'picture.part_largest_kb', 'picture.part_largest_kb_cut',
            'home.set_largest')
GONE_KEYS = ('picture.part_ms', 'picture.part_ms_cut', 'picture.part_buffer_ms', 'picture.part_buffer_ms_cut')
MS_UNITS = re.compile(r'\b(ms|мс)\b|毫秒')


def _plan(fps, mbit, enc='h264_nvenc', preset='fps'):
    return SimpleNamespace(preset=preset, fps=fps, mbit=mbit, vbv_frames=2, vbv_frames_set=False,
                           pipelines=[SimpleNamespace(encoder=enc)], encoder_preset={}, source='static')


def _events():
    ev = stream.Events.__new__(stream.Events)
    ev._now, ev._change, ev._buffer_for, ev._steps = dict.fromkeys(stream.SETTINGS_KEYS), None, None, stream.STEPS
    sent = []
    ev._emit = lambda name, payload: sent.append(payload)
    return ev, sent


def _log_bytes(mbit, fps, enc='h264_nvenc'):
    m = re.match(r'encoder buffer \d+ ms = (\d+) bytes', eyepiece_pc.encoder_buffer_line(mbit, fps, enc))
    return int(m.group(1))


def _table(lang):
    with open(os.path.join(UI, 'i18n', lang + '.json'), encoding='utf-8') as f:
        return json.load(f)


def _screen(name):
    with open(os.path.join(UI, 'screens', name), encoding='utf-8') as f:
        return f.read()


def _kb(n):
    """The screens' `kb` formula (checked against node below)."""
    return str(int(n / 1024 + 0.5))


def test_quality_row_at_50_fps_50_mbit_carries_the_logs_bytes():
    r = home.plan_row(_plan(50, 50.0))
    assert r['vbv_bytes'] == _log_bytes(50.0, 50) == 898576 and r['vbv_cut'] is True
    assert _kb(r['vbv_bytes']) == '878'


def test_quality_row_at_auto_100_fps_30_mbit_carries_the_logs_bytes():
    r = home.plan_row(_plan(100, 30.0, preset='latency'))
    assert r['vbv_bytes'] == _log_bytes(30.0, 100) == 937500 and r['vbv_cut'] is False
    assert _kb(r['vbv_bytes']) == '916'


@pytest.mark.parametrize('enc', ['h264_amf', 'h264_vaapi', None])
def test_no_size_where_the_window_shows_pictures_or_nothing(enc):
    assert home.plan_row(_plan(50, 50.0, enc))['vbv_bytes'] is None


def test_running_window_carries_bytes_and_resizes_them_on_a_step():
    ev, sent = _events()
    ev.plan_settings(_plan(50, 50.0), 'ddagrab', 'h264_nvenc', 50, 50.0)
    assert (sent[-1]['vbv_bytes'], sent[-1]['vbv_cut']) == (_log_bytes(50.0, 50), True)
    ev._settings({'why': 'step_up'}, fps=100, mbit=30.0)
    assert (sent[-1]['vbv_bytes'], sent[-1]['vbv_cut']) == (_log_bytes(30.0, 100), False)


@pytest.mark.parametrize('lang', LANGS)
def test_size_strings_in_every_language_without_ms(lang):
    t = _table(lang)
    for key in NEW_KEYS:
        assert not MS_UNITS.search(t[key]), (lang, key, t[key])
    for key in NEW_KEYS[:4]:
        assert '{n}' in t[key], (lang, key)
    assert t['picture.part_largest_kb'].endswith(t['picture.part_kb'])
    cut = t['picture.part_kb_cut'][len(t['picture.part_kb']):]           # the plain-language cut explanation
    assert t['picture.part_kb_cut'].startswith(t['picture.part_kb']) and cut.strip()
    assert t['picture.part_largest_kb_cut'] == t['picture.part_largest_kb'] + cut
    assert any(m in cut for m in ('1 MiB', '1 Mio', '1 МиБ', '1 МіБ', '1-MiB')), (lang, cut)
    assert not any(k in t for k in GONE_KEYS), lang


AGREES = {'fr': 'réduite', 'it': 'tagliata', 'pt-BR': 'cortada', 'pl': 'przycięta', 'nl': 'beperkt'}


@pytest.mark.parametrize('lang', sorted(AGREES))
def test_cut_note_agrees_with_the_feminine_picture(lang):
    """The old note agreed with the masculine "buffer"; "image"/"immagine"/"imagem"/"klatka" are feminine (nl: the
    participle, not the imperative "beperk"). de, ru, cs, uk: participle or impersonal form, no change needed."""
    t = _table(lang)
    for key in ('picture.part_kb_cut', 'picture.part_largest_kb_cut'):
        assert ('(' + AGREES[lang] + ' ') in t[key], (lang, key, t[key])


def test_fourteen_languages():
    assert len(LANGS) == 16


def test_screens_show_the_size_and_never_the_ms():
    for name, var in (('home.html', 's'), ('picture.html', 'r')):
        text = _screen(name)
        assert var + '.vbv_bytes' in text and 'kb(' + var + '.vbv_bytes)' in text, name
        assert 'num(' + var + '.vbv_ms)' not in text and not any(k in text for k in GONE_KEYS), name
        for key in re.findall(r"'((?:picture|home)\.[a-z0-9_.]+)'", text):
            if 'buffer' in key or '_kb' in key or 'largest' in key:
                assert not MS_UNITS.search(_table('en').get(key, '')), (name, key)


@pytest.mark.skipif(not shutil.which('node'), reason='node not on PATH')
@pytest.mark.parametrize('name', ['home.html', 'picture.html'])
def test_screen_kb_formula_gives_878_and_916(name):
    line = next(ln.strip() for ln in _screen(name).splitlines() if ln.strip().startswith('const kb = '))
    out = subprocess.run(['node', '-e', line + ' console.log(kb(898576), kb(937500), kb(1048576));'],
                         capture_output=True, text=True, timeout=30)
    assert out.stdout.split() == ['878', '916', '1024'], (out.stdout, out.stderr)


def test_window_texts_at_50_50_and_auto_100_30():
    t = _table('en')
    big, auto = home.plan_row(_plan(50, 50.0)), home.plan_row(_plan(100, 30.0, preset='latency'))
    row = t['picture.part_largest_kb_cut' if big['vbv_cut'] else 'picture.part_largest_kb']
    assert row.replace('{n}', _kb(big['vbv_bytes'])) == "largest picture: 878 KB (cut to the goggles' 1 MiB limit)"
    row = t['picture.part_largest_kb_cut' if auto['vbv_cut'] else 'picture.part_largest_kb']
    assert row.replace('{n}', _kb(auto['vbv_bytes'])) == 'largest picture: 916 KB'
    assert t['home.set_largest'] == 'Largest picture'


def test_run_log_buffer_line_keeps_ms_and_bytes():
    line = eyepiece_pc.encoder_buffer_line(50.0, 50, 'h264_nvenc')
    assert line.startswith('encoder buffer 180 ms = 898576 bytes (7188608 bits) at 40 Mbit/s'), line
