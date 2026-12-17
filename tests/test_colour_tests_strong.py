"""tools/colour-tests: the `scale` picture, check_scale.py and make_film.py (strong colours, #199).

Standard library only, as the tools: the patches are the numbers the readings depend on, the checker reads a stream
picture patch by patch and finds where Cb or Cr passes the cut, and the film's ffmpeg expressions use only what geq
knows, in the film's own units. No ffmpeg is run here.
"""
import importlib.util
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / 'tools' / 'colour-tests'
sys.path.insert(0, str(TOOLS))


def _load(name):
    spec = importlib.util.spec_from_file_location('colour_tests_' + name, TOOLS / (name + '.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


mp, cs, mf = _load('make_pictures'), _load('check_scale'), _load('make_film')


def _ycbcr(rgb):
    r, g, b = (v / 255.0 for v in rgb)
    y = 0.2126 * r + 0.7152 * g + 0.0722 * b
    return y, (b - y) / 1.8556, (r - y) / 1.5748


def test_the_scale_is_twelve_rows_of_ten_touching_patches():
    c = mp.scale()
    assert (c.w, c.h) == (1920, 1080) and len(mp.SCALE_ROWS) == 12
    for r, (_name, colour) in enumerate(mp.SCALE_ROWS):
        y = mp.SCALE_Y0 + r * mp.SCALE_RH
        for step in range(1, 11):
            x = mp.SCALE_X0 + (step - 1) * mp.SCALE_PW
            want = mp.scale_value(colour, step)
            assert c.get(x, y) == want and c.get(x + mp.SCALE_PW - 1, y + mp.SCALE_PH - 1) == want
        assert mp.scale_value(colour, 10) == colour
    last = mp.SCALE_Y0 + 11 * mp.SCALE_RH + mp.SCALE_PH - 1
    assert last < 1080 and mp.SCALE_X0 + 10 * mp.SCALE_PW <= 1920


def test_the_rows_cover_positive_cb_and_cr_and_a_check():
    big_cr = {n for n, c in mp.SCALE_ROWS if _ycbcr(c)[2] > 0.31}
    big_cb = {n for n, c in mp.SCALE_ROWS if _ycbcr(c)[1] > 0.31}
    calm = {n for n, c in mp.SCALE_ROWS if max(_ycbcr(c)[1:]) < 0.15}
    assert big_cr == {'RED', 'MAGENTA', 'PINK'} and big_cb == {'BLUE', 'DEEP BLUE', 'VIOLET', 'MAGENTA'}
    assert calm == {'YELLOW', 'GREEN', 'CYAN', 'SKIN', 'GREY'}               # untouched by a knee at K 0.15
    assert 0.25 < _ycbcr(dict(mp.SCALE_ROWS)['ORANGE'])[2] < 0.30          # orange: touched, never cut


def _stream_picture(knee=None):
    """A yuv420p 1920x1080 picture of the scale as a limited-range BT.709 encoder writes it (only the middle of each
    patch is filled: that is what the checker reads), with an optional knee on Cb and Cr."""
    w, h = 1920, 1080
    yuv = bytearray(w * h * 3 // 2)
    for r, (_n, colour) in enumerate(mp.SCALE_ROWS):
        for step in range(1, 11):
            y, cb, cr = _ycbcr(mp.scale_value(colour, step))
            if knee:
                k, c = knee
                cb, cr = (k + (v - k) * (c - k) / (0.5 - k) if v > k else v for v in (cb, cr))
            x0 = mp.SCALE_X0 + (step - 1) * mp.SCALE_PW + 30
            y0 = mp.SCALE_Y0 + r * mp.SCALE_RH + 10
            for yy in range(y0, y0 + mp.SCALE_PH - 20):
                yuv[yy * w + x0:yy * w + x0 + mp.SCALE_PW - 60] = bytes([round(16 + 219 * y)]) * (mp.SCALE_PW - 60)
            for yy in range(y0 // 2, (y0 + mp.SCALE_PH - 20) // 2):
                for base, v in ((w * h, cb), (w * h * 5 // 4, cr)):
                    o = base + yy * (w // 2) + x0 // 2
                    yuv[o:o + (mp.SCALE_PW - 60) // 2] = bytes([round(128 + 224 * v)]) * ((mp.SCALE_PW - 60) // 2)
    return bytes(yuv)


def test_the_checker_finds_where_a_row_passes_the_cut():
    lines = cs.report(_stream_picture(), 0.305)
    assert len(lines) == 12
    cut = {int(l.split()[0]): l.rsplit(' ', 1)[1] for l in lines}
    # without a knee: red, deep blue, violet, magenta, pink from patch 7, blue from 8; the others never
    assert cut == {1: '7', 2: '-', 3: '-', 4: '-', 5: '-', 6: '8', 7: '7', 8: '7', 9: '7', 10: '7', 11: '-', 12: '-'}
    assert all(int(re.search(r'smallest step +(\d+)', l).group(1)) >= 20 for l in lines)
    assert lines[11].split('|')[0].split()[-1] == '255,255,255'


def test_with_the_knees_no_row_passes_the_cut_and_every_step_stays():
    lines = cs.report(_stream_picture(knee=(0.15, 0.29)), 0.305)
    assert all(l.endswith('from patch -') for l in lines)
    # 10 code values or more between neighbours (9 for deep blue, whose brightness is small); with K 0.25 deep blue
    # kept 4 and red 6, too little to see
    assert all(int(re.search(r'smallest step +(\d+)', l).group(1)) >= 9 for l in lines)


def test_the_checker_unwraps_the_helpers_records():
    au1, au2 = b'\x00\x00\x00\x01\x09\xf0', b'\x00\x00\x00\x01\x65\x88'
    data = (cs.SGLF.pack(b'SGLV', 16, 0, 0) + b'\x00' * 16 + cs.SGLF.pack(b'SGLF', len(au1), 1, 5) + au1 +
            cs.SGLF.pack(b'SGLF', len(au2), 0, 6) + au2)
    assert cs.unwrap_sglf(data) == au1 + au2


def test_the_film_draws_in_its_own_units_with_what_geq_knows():
    assert [n for n, _ in mf.SCENES] == ['RED', 'ORANGE', 'MAGENTA', 'GREEN', 'BLUE', 'YELLOW', 'CYAN', 'SKIN',
                                          'FIRE']
    for _name, colour in mf.SCENES:
        f = mf.scene_filter(colour)
        assert f.startswith("color=c=black:s=480x270:r=30:d=8,format=gbrp,geq=r='")
        body = re.sub(r'\(X\*2\)|\(Y\*2\)', '', f[f.index('geq='):])
        assert 'XX' not in body and 'YY' not in body
        assert not re.search(r'(?<![A-Za-z])[XY](?![A-Za-z(])', body), body       # every X and Y is scaled
        names = set(re.findall(r'[A-Za-z_]+', body)) - {'geq', 'r', 'g', 'b'}
        assert names <= {'st', 'ld', 'sin', 'cos', 'sqrt', 'max', 'clip', 'between', 'if', 'lt', 'PI', 'T'}, names
        assert f.count("'") == 6
    assert mf.label('9 FIRE').w <= 120 and mf.label('9 FIRE').h == 24


def test_the_readme_names_the_tools():
    readme = (TOOLS / 'README.md').read_text(encoding='utf-8')
    for word in ('`scale`', 'check_scale.py', 'make_film.py', '%SHRAMKO_NATIVE_RED_KNEE%', '%SHRAMKO_NATIVE_BLUE_KNEE%'):
        assert word in readme, word
