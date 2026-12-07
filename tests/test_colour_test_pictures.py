"""tools/colour-tests/make_pictures.py: the pictures are what their README says they are.

Standard library only, as the tool itself: every picture is a valid 1920x1080 PNG, the colours of the fields are the
numbers the reading in the goggles depends on, the bars sit where their K says, the half and quarter pixels move the
colour and not the brightness, and the arithmetic behind "a wrong matrix clips the digit away" holds.
"""
import importlib.util
import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location('colour_test_pictures', ROOT / 'tools' / 'colour-tests' / 'make_pictures.py')
mp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mp)

K = {'601': (0.299, 0.587, 0.114), '709': (0.2126, 0.7152, 0.0722)}


def shown(rgb, pictures, display):
    """What a display that converts with `display` shows of a colour converted with `pictures` (full precision
    in between, clipped to 0..255 at the end, as a display does)."""
    kr, kg, kb = K[pictures]
    y = kr * rgb[0] + kg * rgb[1] + kb * rgb[2]
    cb, cr = (rgb[2] - y) / (2 * (1 - kb)), (rgb[0] - y) / (2 * (1 - kr))
    kr, kg, kb = K[display]
    r, b = y + 2 * (1 - kr) * cr, y + 2 * (1 - kb) * cb
    g = (y - kr * r - kb * b) / kg
    return tuple(min(255, max(0, round(v))) for v in (r, g, b))


def _decode_png(data):
    assert data[:8] == b'\x89PNG\r\n\x1a\n'
    at, chunks = 8, []
    while at < len(data):
        n, kind = struct.unpack('>I4s', data[at:at + 8])
        body = data[at + 8:at + 8 + n]
        assert struct.unpack('>I', data[at + 8 + n:at + 12 + n])[0] == zlib.crc32(kind + body)
        chunks.append((kind, body))
        at += 12 + n
    assert [k for k, _ in chunks] == [b'IHDR', b'IDAT', b'IEND']
    w, h, depth, colour, comp, flt, lace = struct.unpack('>IIBBBBB', chunks[0][1])
    assert (depth, colour, comp, flt, lace) == (8, 2, 0, 0, 0)
    raw = zlib.decompress(chunks[1][1])
    assert len(raw) == h * (1 + w * 3) and set(raw[::1 + w * 3]) == {0}
    return w, h, b''.join(raw[y * (1 + w * 3) + 1:(y + 1) * (1 + w * 3)] for y in range(h))


def test_every_picture_is_a_1920x1080_png_of_its_canvas(tmp_path):
    assert mp.main([str(tmp_path)]) == 0
    assert sorted(p.stem for p in tmp_path.iterdir()) == sorted(mp.PICTURES)
    for name, make in mp.PICTURES.items():
        w, h, pixels = _decode_png((tmp_path / (name + '.png')).read_bytes())
        assert (w, h) == (1920, 1080), name
        assert pixels == bytes(make().buf), name                 # and the same picture every time


def test_main_lists_the_pictures_and_refuses_an_unknown_name(tmp_path, capsys):
    assert mp.main(['--list']) == 0
    listed = [line.split()[0] for line in capsys.readouterr().out.splitlines()]
    assert listed == list(mp.PICTURES)
    assert mp.main([str(tmp_path), 'no-such-picture']) == 2
    assert not list(tmp_path.iterdir())
    assert mp.main([str(tmp_path), 'ramps']) == 0
    assert [p.name for p in tmp_path.iterdir()] == ['ramps.png']


def test_the_green_bar_is_in_the_colour_planes_only():
    # BT.709 luma of the green bar and of its grey background: 128.0 both, so the luma plane is flat across it
    assert abs(mp.luma709(mp.ISO_GREEN) - mp.luma709(mp.GREY)) < 0.05
    assert mp.GREY == (128, 128, 128)


def test_the_matrix_fields_and_their_digits():
    f = mp.MATRIX_FIELD
    assert f == 236
    digits = list(mp.MATRIX_DIGITS.values())
    assert len(set(digits)) == len(digits) == 6                   # no answer from memory
    assert all(len(set(d)) == 3 for d in digits)                  # nor from the neighbouring field
    for n in mp.MATRIX_DIGITS:
        c = mp.matrix(n)
        for x0, back, front in ((60, (190, 190, 190), (225, 225, 225)), (680, (0, f, 0), (0, 255, 0)),
                                (1300, (f, 0, 0), (255, 0, 0))):
            seen = {c.get(x, y) for y in range(190, 901, 5) for x in range(x0, x0 + 560, 5)}
            assert seen == {back, front}, (n, x0, seen)


def test_a_wrong_matrix_clips_the_digit_away():
    f = mp.MATRIX_FIELD
    green, green_digit, red, red_digit = (0, f, 0), (0, 255, 0), (f, 0, 0), (255, 0, 0)

    def gone(a, b):
        return max(abs(x - y) for x, y in zip(a, b)) <= 4

    # the matching matrix: both digits are there (19 of 255)
    for m in ('601', '709'):
        assert shown(green, m, m) == green and shown(green_digit, m, m) == green_digit
        assert shown(red, m, m) == red and shown(red_digit, m, m) == red_digit
    # BT.709 pictures on a BT.601 display: green comes out 1.172 times, field and digit clip to 255
    assert gone(shown(green, '709', '601'), shown(green_digit, '709', '601'))
    assert shown(green, '709', '601')[1] == 255
    assert not gone(shown(red, '709', '601'), shown(red_digit, '709', '601'))
    # BT.601 pictures on a BT.709 display: red comes out 1.086 times and clips; green is darker (0.845) and stays
    assert gone(shown(red, '601', '709'), shown(red_digit, '601', '709'))
    assert shown(red, '601', '709')[0] == 255
    assert not gone(shown(green, '601', '709'), shown(green_digit, '601', '709'))
    # what 1.6.3's chains show of pure green (#199 read 216 from the stream's 8-bit values; 215.5 before rounding)
    r, g, b = shown((0, 255, 0), '601', '709')
    assert (r, b) == (0, 0) and g in (215, 216)


def _edge(c, y, x_from, x_to, colour):
    return next(x for x in range(x_from, x_to) if c.get(x, y) == colour)


def test_the_coarse_bars_sit_k_pixels_apart():
    c = mp.shift_coarse()
    for i, k in enumerate((-2, 0, 1, 2, 3, 4)):
        xc = 200 + i * 300
        assert _edge(c, 250, xc - 20, xc + 30, mp.WHITE) == xc
        assert _edge(c, 450, xc - 20, xc + 30, mp.ISO_GREEN) == xc + k
    for i, k in enumerate((-2, -1, 0, 1, 2)):
        x0 = 160 + i * 350
        assert next(y for y in range(780, 830) if c.get(x0 + 50, y) == mp.WHITE) == 800
        assert next(y for y in range(780, 830) if c.get(x0 + 200, y) == mp.ISO_GREEN) == 800 + k


def _colour_centre(get, y, x_from, x_to):
    """Centre of the green bar along x on row y: the bar is green minus grey in the red channel (128 -> 0)."""
    weights = [(x, 128 - get(x, y)[0]) for x in range(x_from, x_to)]
    return sum(x * v for x, v in weights) / sum(v for _, v in weights)


def test_half_pixels_move_the_colour_and_keep_the_luma_flat():
    c = mp.shift_fine()
    x0, y0 = 30, 70                                               # place 1
    for i, k in enumerate(mp.FINE_STEPS):
        xc = x0 + 90 + i * 56
        row = y0 + 90 + 40                                        # inside the green bar
        assert abs(_colour_centre(c.get, row, xc - 6, xc + 20) - (xc + k + 4.5)) < 0.02, k
        assert all(abs(mp.luma709(c.get(x, row)) - 128) < 0.7 for x in range(xc - 6, xc + 20)), k
    for j, k in enumerate((-0.5, 0.0, 0.5)):
        xh, yh = x0 + 380, y0 + 20 + j * 62
        col = [(y, 128 - c.get(xh + 60, y)[0]) for y in range(yh - 4, yh + 16)]
        centre = sum(y * v for y, v in col) / sum(v for _, v in col)
        assert abs(centre - (yh + k + 4.5)) < 0.02, k


def test_quarter_pixels_move_the_colour_of_a_row_and_not_its_brightness():
    tile = mp._line_tile()
    assert mp.LINE_STEPS[3] == 0.0 and len(mp.LINE_STEPS) == 7
    base = _colour_centre(tile.get, 80, 30, 52)                   # the first joint's green half
    for dx in mp.LINE_STEPS:
        moved = mp._move_colour(tile, dx)
        assert abs(_colour_centre(moved.get, 80, 30, 52) - (base + dx)) < 0.03, dx
        for y in (20, 80):
            for x in range(0, tile.w, 3):
                assert abs(mp.luma709(moved.get(x, y)) - mp.luma709(tile.get(x, y))) < 1.0, (dx, x, y)
    assert bytes(mp._move_colour(tile, 0.0).buf) == bytes(tile.buf)
