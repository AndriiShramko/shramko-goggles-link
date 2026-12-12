"""Test pictures for how the goggles show colour: which matrix they convert with, where they draw the colour, and
where they cut a strong colour.

    python tools/colour-tests/make_pictures.py OUTDIR            all pictures, 1920x1080 PNG
    python tools/colour-tests/make_pictures.py OUTDIR matrix-1   only the named ones
    python tools/colour-tests/make_pictures.py --list

Each picture gives a one-glance answer in the goggles (a digit that is readable or gone, a bar that is straight or
not). README.md next to this file says what to stream, what to look for and what each answer means; issue #199
has the first readings (Goggles 3, firmware 01.00.1400). Standard library only: no Pillow, no download.

Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
import os
import struct
import sys
import zlib

W, H = 1920, 1080
BLACK, WHITE, GREY = (0, 0, 0), (255, 255, 255), (128, 128, 128)
LABEL, DARK = (235, 235, 235), (50, 50, 50)
# Pure green with the luma of GREY in BT.709 (0.7152 * 179 = 128.0): on a grey background the stream carries it in
# the colour planes only, so where the goggles draw it is where they draw colour.
ISO_GREEN = (0, 179, 0)

_GLYPHS = {   # 5 x 7 dots, seven rows from the top, '#' = ink
    '0': '.###. #...# #..## #.#.# ##..# #...# .###.',
    '1': '..#.. .##.. ..#.. ..#.. ..#.. ..#.. .###.',
    '2': '.###. #...# ....# ...#. ..#.. .#... #####',
    '3': '##### ...#. ..#.. ...#. ....# #...# .###.',
    '4': '...#. ..##. .#.#. #..#. ##### ...#. ...#.',
    '5': '##### #.... ####. ....# ....# #...# .###.',
    '6': '..##. .#... #.... ####. #...# #...# .###.',
    '7': '##### ....# ...#. ..#.. .#... .#... .#...',
    '8': '.###. #...# #...# .###. #...# #...# .###.',
    '9': '.###. #...# #...# .#### ....# ...#. .##..',
    'A': '.###. #...# #...# ##### #...# #...# #...#',
    'B': '####. #...# #...# ####. #...# #...# ####.',
    'C': '.###. #...# #.... #.... #.... #...# .###.',
    'D': '####. #...# #...# #...# #...# #...# ####.',
    'E': '##### #.... #.... ####. #.... #.... #####',
    'F': '##### #.... #.... ####. #.... #.... #....',
    'G': '.###. #...# #.... #.### #...# #...# .####',
    'H': '#...# #...# #...# ##### #...# #...# #...#',
    'I': '.###. ..#.. ..#.. ..#.. ..#.. ..#.. .###.',
    'J': '..### ...#. ...#. ...#. ...#. #..#. .##..',
    'K': '#...# #..#. #.#.. ##... #.#.. #..#. #...#',
    'L': '#.... #.... #.... #.... #.... #.... #####',
    'M': '#...# ##.## #.#.# #.#.# #...# #...# #...#',
    'N': '#...# ##..# #.#.# #..## #...# #...# #...#',
    'O': '.###. #...# #...# #...# #...# #...# .###.',
    'P': '####. #...# #...# ####. #.... #.... #....',
    'Q': '.###. #...# #...# #...# #.#.# #..#. .##.#',
    'R': '####. #...# #...# ####. #.#.. #..#. #...#',
    'S': '.#### #.... #.... .###. ....# ....# ####.',
    'T': '##### ..#.. ..#.. ..#.. ..#.. ..#.. ..#..',
    'U': '#...# #...# #...# #...# #...# #...# .###.',
    'V': '#...# #...# #...# #...# #...# .#.#. ..#..',
    'W': '#...# #...# #...# #.#.# #.#.# ##.## #...#',
    'X': '#...# #...# .#.#. ..#.. .#.#. #...# #...#',
    'Y': '#...# #...# .#.#. ..#.. ..#.. ..#.. ..#..',
    'Z': '##### ....# ...#. ..#.. .#... #.... #####',
    '-': '..... ..... ..... ##### ..... ..... .....',
    '.': '..... ..... ..... ..... ..... .##.. .##..',
    ',': '..... ..... ..... ..... ..#.. ..#.. .#...',
    ':': '..... .##.. .##.. ..... .##.. .##.. .....',
    '?': '.###. #...# ....# ...#. ..#.. ..... ..#..',
    '/': '....# ....# ...#. ..#.. .#... #.... #....',
    '+': '..... ..#.. ..#.. ##### ..#.. ..#.. .....',
    '=': '..... ..... ##### ..... ##### ..... .....',
    ' ': '..... ..... ..... ..... ..... ..... .....',
}
_FONT = {ch: rows.replace(' ', '') for ch, rows in _GLYPHS.items()}
assert all(len(dots) == 35 for dots in _FONT.values())


class Canvas:
    """A W x H picture of RGB bytes."""

    def __init__(self, background=BLACK, w=W, h=H):
        self.w, self.h = w, h
        self.buf = bytearray(bytes(background) * (w * h))

    def rect(self, x0, y0, x1, y1, colour):
        """Fill x0..x1, y0..y1, both ends included."""
        if not (0 <= x0 <= x1 < self.w and 0 <= y0 <= y1 < self.h):
            raise ValueError('outside the picture: %r' % ((x0, y0, x1, y1),))
        line = bytes(colour) * (x1 - x0 + 1)
        for y in range(y0, y1 + 1):
            o = (y * self.w + x0) * 3
            self.buf[o:o + len(line)] = line

    def put(self, x, y, colour):
        o = (y * self.w + x) * 3
        self.buf[o:o + 3] = bytes(colour)

    def get(self, x, y):
        o = (y * self.w + x) * 3
        return tuple(self.buf[o:o + 3])

    def text(self, x, y, string, scale, colour):
        """Upper-case text of the 5 x 7 font, each dot `scale` pixels; returns the x after it."""
        for ch in string.upper():
            dots = _FONT[ch]
            for i, dot in enumerate(dots):
                if dot == '#':
                    cx, cy = x + (i % 5) * scale, y + (i // 5) * scale
                    self.rect(cx, cy, cx + scale - 1, cy + scale - 1, colour)
            x += 6 * scale
        return x

    def paste(self, other, x, y):
        for row in range(other.h):
            o = ((y + row) * self.w + x) * 3
            self.buf[o:o + other.w * 3] = other.buf[row * other.w * 3:(row + 1) * other.w * 3]

    def png(self):
        def chunk(kind, data):
            return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))
        raw = b''.join(b'\x00' + bytes(self.buf[y * self.w * 3:(y + 1) * self.w * 3]) for y in range(self.h))
        return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', self.w, self.h, 8, 2, 0, 0, 0)) +
                chunk(b'IDAT', zlib.compress(raw, 6)) + chunk(b'IEND', b''))


def luma709(rgb):
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]


def _mix(a, b, t):
    return tuple(int(round(a[i] * (1 - t) + b[i] * t)) for i in range(3))


def _vbar(c, x, y0, y1, width, colour, shift=0.0, back=GREY):
    """A standing bar whose left edge is at x + shift. A half pixel is made by blending the two edge columns with
    the background, which keeps the luma flat when the bar has the background's luma."""
    whole = int(shift // 1)
    frac = shift - whole
    x += whole
    if frac == 0:
        c.rect(x, y0, x + width - 1, y1, colour)
        return
    c.rect(x, y0, x, y1, _mix(back, colour, 1 - frac))
    c.rect(x + 1, y0, x + width - 1, y1, colour)
    c.rect(x + width, y0, x + width, y1, _mix(back, colour, frac))


def _hbar(c, x0, x1, y, height, colour, shift=0.0, back=GREY):
    """A lying bar whose top edge is at y + shift."""
    whole = int(shift // 1)
    frac = shift - whole
    y += whole
    if frac == 0:
        c.rect(x0, y, x1, y + height - 1, colour)
        return
    c.rect(x0, y, x1, y, _mix(back, colour, 1 - frac))
    c.rect(x0, y + 1, x1, y + height - 1, colour)
    c.rect(x0, y + height, x1, y + height, _mix(back, colour, frac))


# ---- which matrix: a digit that a wrong matrix clips away -------------------------------------------------------

MATRIX_DIGITS = {1: '582', 2: '364', 3: '947', 4: '729', 5: '463', 6: '852'}     # grey, green, red field
MATRIX_FIELD = 236      # field (0,236,0), digit (0,255,0): BT.709 pictures on a BT.601 display clip both to 255


def matrix(n):
    """Which matrix: three fields with one digit each, a wrong matrix clips a digit away.

    GREY (190 / 225) is the check: always readable. GREEN and RED: field 236, digit 255. Pictures converted with BT.709 and shown with BT.601 come out with green 1.172 times: field and
    digit both clip and the green digit is gone. BT.601 pictures shown with BT.709 give red 1.086 times: the red
    digit is gone. With the matching matrix both stay (the red one is faint: 19 of 255)."""
    c = Canvas(BLACK)
    c.text(60, 30, 'MATRIX %d' % n, 12, WHITE)
    c.text(700, 54, 'WHICH DIGIT IS IN EACH FIELD?', 6, LABEL)
    grey, green, red = MATRIX_DIGITS[n]
    f = MATRIX_FIELD
    for x0, name, back, front, digit in ((60, 'GREY', (190, 190, 190), (225, 225, 225), grey),
                                         (680, 'GREEN', (0, f, 0), (0, 255, 0), green),
                                         (1300, 'RED', (f, 0, 0), (255, 0, 0), red)):
        c.rect(x0, 190, x0 + 559, 900, back)
        c.text(x0 + 130, 335, digit, 60, front)               # 300 x 420 px
        c.text(x0, 925, name, 8, LABEL)
    return c


# ---- ramps ----------------------------------------------------------------------------------------------------

def ramps():
    """Which matrix, by counting: green, red and grey in eight blocks from 185 to 255.

    A matrix mix-up changes the brightness of a pure
    colour and clips its top blocks into one: count the blocks that differ."""
    c = Canvas(BLACK)
    c.text(60, 20, 'RAMPS', 10, WHITE)
    c.text(480, 36, 'HOW MANY BLOCKS DIFFER IN EACH ROW?', 6, LABEL)
    values = [185 + 10 * i for i in range(8)]
    for name, y, colour in (('GREEN', 150, lambda v: (0, v, 0)), ('RED', 440, lambda v: (v, 0, 0)),
                            ('GREY', 730, lambda v: (v, v, v))):
        c.text(20, y + 70, name, 5, LABEL)
        for i, v in enumerate(values):
            x = 200 + i * 200
            c.rect(x, y, x + 199, y + 179, colour(v))
            c.text(x + 80, y + 195, str(i + 1), 7, LABEL)
    return c


# ---- where the colour is drawn: a joint of a white bar and a green bar ------------------------------------------

def _joints(c, x0, y0, shifts, names, bar=10, length=100, pitch=70):
    for i, (k, name) in enumerate(zip(shifts, names)):
        xc = x0 + i * pitch
        c.rect(xc, y0, xc + bar - 1, y0 + length - 1, WHITE)
        _vbar(c, xc, y0 + length, y0 + 2 * length - 1, bar, ISO_GREEN, k)
        c.text(xc - 6, y0 + 2 * length + 10, name, 5, LABEL)


def shift_coarse():
    """Where the colour is drawn, in whole pixels, at one place.

    Top row: a white bar and under it a green bar drawn K = -2, 0, 1, 2, 3, 4 px to the right (panels 1 to 6).
    The panel where the two form one straight bar says how far left of the brightness the goggles draw colour.
    Bottom row: a lying white bar and right of it a green bar K = -2, -1, 0, 1, 2 px lower (panels 1 to 5)."""
    c = Canvas(GREY)
    c.text(60, 20, 'SHIFT COARSE', 10, WHITE)
    c.text(60, 110, 'TOP: IN WHICH PANEL ARE THE TWO BARS ONE STRAIGHT BAR?', 5, LABEL)
    for i, k in enumerate((-2, 0, 1, 2, 3, 4)):
        xc = 200 + i * 300
        c.rect(xc, 190, xc + 11, 349, WHITE)
        c.rect(xc + k, 350, xc + k + 11, 509, ISO_GREEN)
        c.text(xc - 110, 300, str(i + 1), 13, DARK)
    c.text(60, 600, 'BOTTOM: THE SAME FOR THE LYING BARS', 5, LABEL)
    for i, k in enumerate((-2, -1, 0, 1, 2)):
        x0 = 160 + i * 350
        c.rect(x0, 800, x0 + 139, 811, WHITE)
        c.rect(x0 + 140, 800 + k, x0 + 279, 811 + k, ISO_GREEN)
        c.text(x0 + 110, 860, str(i + 1), 13, DARK)
    return c


def shift_panel():
    """Where the colour is drawn, at nine places: is the shift the same over the whole panel?

    At each place three joints A, B, C with K = 2, 3, 4 px and one lying joint (K = 0)."""
    c = Canvas(GREY)
    c.text(30, 10, 'SHIFT PANEL: AT EACH PLACE, WHICH OF A B C IS STRAIGHT? LYING BAR STRAIGHT?', 4, LABEL)
    n = 0
    for y0 in (70, 400, 730):
        for x0 in (30, 760, 1490):
            n += 1
            c.text(x0, y0 + 60, str(n), 15, DARK)
            _joints(c, x0 + 110, y0, (2, 3, 4), 'ABC')
            c.rect(x0 + 300, y0 + 96, x0 + 349, y0 + 105, WHITE)
            c.rect(x0 + 350, y0 + 96, x0 + 399, y0 + 105, ISO_GREEN)
    return c


FINE_STEPS = (-1.0, -0.5, 0.0, 0.5, 1.0)


def shift_fine():
    """Where the colour is drawn, in half pixels, at five places (for a stream that takes the shift out).

    At each place five joints A to E with K = -1, -0.5, 0, 0.5, 1 px and three lying joints 1 to 3 with
    the green part -0.5, 0, 0.5 px lower. For a stream that already takes the shift out: C and 2 straight mean
    it is right; D means half a pixel more is needed, B half a pixel less."""
    c = Canvas(GREY)
    c.text(560, 20, 'SHIFT FINE', 9, WHITE)
    c.text(560, 110, 'WHICH OF A-E IS STRAIGHT?', 5, LABEL)
    c.text(560, 160, 'WHICH OF 1-3 IS STRAIGHT?', 5, LABEL)
    for n, (x0, y0) in enumerate(((30, 70), (1380, 70), (734, 330), (30, 790), (1380, 790)), 1):
        c.text(x0, y0 + 40, str(n), 14, DARK)
        _joints(c, x0 + 90, y0, FINE_STEPS, 'ABCDE', length=90, pitch=56)
        for j, k in enumerate((-0.5, 0.0, 0.5)):
            xh, yh = x0 + 380, y0 + 20 + j * 62
            c.rect(xh, yh, xh + 39, yh + 9, WHITE)
            _hbar(c, xh + 40, xh + 79, yh, 10, ISO_GREEN, k)
            c.text(xh + 88, yh - 12, str(j + 1), 5, LABEL)
    _look(c, 580, 610)
    return c


def _look(c, x0, y0):
    """What real content looks like: a green and a red field on black, thin lines and small text on white."""
    c.rect(x0, y0, x0 + 369, y0 + 429, BLACK)
    c.rect(x0 + 40, y0 + 40, x0 + 169, y0 + 389, (0, 220, 0))
    c.rect(x0 + 210, y0 + 40, x0 + 339, y0 + 389, (220, 0, 0))
    wx = x0 + 400
    c.rect(wx, y0, wx + 369, y0 + 429, WHITE)
    x = wx + 30
    for width in (1, 2):
        for colour in ((0, 200, 0), (220, 0, 0), (0, 0, 230), BLACK):
            for odd in (0, 1):
                xx = x + (odd if x % 2 == 0 else 1 - odd)
                c.rect(xx, y0 + 20, xx + width - 1, y0 + 150, colour)
                x += 20
    for i, (word, colour) in enumerate((('GREEN', (0, 160, 0)), ('RED', (220, 0, 0)), ('BLUE', (0, 0, 230)),
                                        ('BLACK', BLACK))):
        c.text(wx + 30, y0 + 190 + i * 55, word + ' TEXT 123', 3, colour)


def look():
    """What real content looks like: fields, thin lines and text, large.

    A white or grey stripe on the right edge of a field, a second line
    left of a thin line and unreadable coloured text are what a colour drawn left of the brightness looks like."""
    c = Canvas(GREY)
    c.text(60, 20, 'LOOK', 10, WHITE)
    c.text(360, 24, 'STRIPE ON THE RIGHT EDGE OF A FIELD?', 5, LABEL)
    c.text(360, 76, 'LINES SINGLE? TEXT READABLE?', 5, LABEL)
    c.rect(60, 150, 900, 1030, BLACK)
    c.rect(130, 220, 449, 959, (0, 220, 0))
    c.rect(520, 220, 839, 959, (220, 0, 0))
    c.rect(960, 150, 1860, 1030, WHITE)
    x = 1010
    for width in (1, 2, 3):
        for colour in ((0, 200, 0), (220, 0, 0), (0, 0, 230), BLACK):
            for odd in (0, 1):
                xx = x + (odd if x % 2 == 0 else 1 - odd)
                c.rect(xx, 190, xx + width - 1, 520, colour)
                x += 30
        x += 30
    for i, (word, colour) in enumerate((('GREEN', (0, 160, 0)), ('RED', (220, 0, 0)), ('BLUE', (0, 0, 230)),
                                        ('BLACK', BLACK))):
        c.text(1010, 600 + i * 100, word + ' TEXT ABC 123', 3, colour)
        c.text(1500, 600 + i * 100, word + ' 123', 5, colour)
    return c


# ---- quarter pixels on thin lines: the colour of a whole row moved against its brightness -----------------------

LINE_STEPS = (-0.75, -0.5, -0.25, 0.0, 0.25, 0.5, 0.75)
TILE_W, TILE_H = 1560, 118


def _line_tile():
    """One row of content on grey: joints of thin lines (white above, green below), thin dark green and red lines
    (brightness and colour), and small text. Every colour here stays inside 0..255 when it is moved."""
    t = Canvas(GREY, TILE_W, TILE_H)
    x = 40
    for width in (2, 2, 3):
        t.rect(x, 8, x + width - 1, 58, WHITE)
        t.rect(x, 59, x + width - 1, 109, ISO_GREEN)
        x += 70
    x = 300
    for width in (1, 2):
        for colour in ((0, 140, 0), (200, 40, 40)):
            for odd in (0, 1):
                t.rect(x + odd, 8, x + odd + width - 1, 109, colour)
                x += 44
    t.text(700, 14, 'GREEN TEXT 123', 3, (0, 125, 0))
    t.text(700, 66, 'RED TEXT 123', 3, (195, 35, 35))
    t.text(1120, 20, 'GREEN 123', 5, (0, 125, 0))
    t.text(1120, 70, 'RED 123', 5, (195, 35, 35))
    return t


def _move_colour(tile, dx):
    """The tile with its colour (R - Y, B - Y of BT.709) moved dx pixels to the right, its brightness left alone.
    Linear between pixels. Rows that are equal are computed once."""
    out = Canvas(GREY, tile.w, tile.h)
    done = {}
    whole = int(dx // 1)
    frac = dx - whole
    for y in range(tile.h):
        row = bytes(tile.buf[y * tile.w * 3:(y + 1) * tile.w * 3])
        if row not in done:
            px = [row[i:i + 3] for i in range(0, len(row), 3)]
            lum = [luma709(p) for p in px]
            cr = [p[0] - l for p, l in zip(px, lum)]
            cb = [p[2] - l for p, l in zip(px, lum)]
            new = bytearray()
            last = tile.w - 1
            for x in range(tile.w):
                a = min(max(x - whole - 1, 0), last)        # the two source pixels of x - dx
                b = min(max(x - whole, 0), last)
                r_y = cr[a] * frac + cr[b] * (1 - frac)
                b_y = cb[a] * frac + cb[b] * (1 - frac)
                r, bl = lum[x] + r_y, lum[x] + b_y
                g = (lum[x] - 0.2126 * r - 0.0722 * bl) / 0.7152
                new += bytes(min(255, max(0, int(round(v)))) for v in (r, g, bl))
            done[row] = bytes(new)
        out.buf[y * tile.w * 3:(y + 1) * tile.w * 3] = done[row]
    return out


def shift_lines():
    """Where the colour is drawn, in quarter pixels, on thin lines and small text.

    Seven rows A to G with the same thin lines and small text; in each row the colour is moved against the
    brightness by -0.75 to +0.75 px in quarter pixels (D = 0). For a stream that already takes the shift out:
    the cleanest row says how much is left (to the right for E, F, G)."""
    c = Canvas(GREY)
    c.text(40, 16, 'SHIFT LINES', 8, WHITE)
    c.text(640, 20, 'IN WHICH ROW IS THE THIN LINE STRAIGHT', 4, LABEL)
    c.text(640, 56, 'AND THE COLOURED LINES AND TEXT CLEANEST?', 4, LABEL)
    tile = _line_tile()
    for i, (dx, name) in enumerate(zip(LINE_STEPS, 'ABCDEFG')):
        y = 110 + i * 136
        c.paste(tile if dx == 0 else _move_colour(tile, dx), 240, y)
        c.text(120, y + 14, name, 12, DARK)
    return c


# ---- strong colours: where the goggles cut a colour ---------------------------------------------------------------

# Ten colours round the colour circle and two weak ones. In BT.709 red, orange, magenta and pink have a large
# positive Cr, blue, deep blue, violet and magenta a large positive Cb; yellow, green and cyan have large negative
# ones; skin and grey have small ones. #199: Goggles 3 cut Cr and Cb above about 0.31 (the helper's --red-knee and
# --blue-knee) and keep the negative ones.
SCALE_ROWS = (('RED', (255, 0, 0)), ('ORANGE', (255, 115, 0)), ('YELLOW', (255, 255, 0)), ('GREEN', (0, 255, 0)),
              ('CYAN', (0, 255, 255)), ('BLUE', (0, 51, 255)), ('DEEP BLUE', (0, 0, 255)), ('VIOLET', (128, 0, 255)),
              ('MAGENTA', (255, 0, 255)), ('PINK', (255, 0, 128)), ('SKIN', (255, 191, 153)), ('GREY', (255, 255, 255)))
SCALE_X0, SCALE_PW, SCALE_Y0, SCALE_RH, SCALE_PH = 380, 152, 140, 78, 64     # patch x, width; row y, pitch, height


def scale_value(colour, step):
    """Patch `step` (1 to 10) of a row: step / 10 of the colour."""
    return tuple(int(round(v * step / 10.0)) for v in colour)


def scale():
    """Strong colours: twelve colours in ten touching patches each, from 10 % to 100 % of the colour.

    Where the goggles cut a colour, the last patches of its row merge and the edges between them go: the answer
    is the patch from which a row looks the same (10 = all differ). Grey, yellow, green, cyan and skin are the check."""
    c = Canvas((20, 20, 20))
    c.text(30, 24, 'SCALE', 8, WHITE)
    c.text(330, 34, 'FROM WHICH PATCH ON DOES A ROW LOOK THE SAME?', 5, LABEL)
    for i in range(10):
        n = str(i + 1)
        c.text(SCALE_X0 + i * SCALE_PW + (SCALE_PW - 30 * len(n)) // 2, 98, n, 5, LABEL)
    for r, (name, colour) in enumerate(SCALE_ROWS):
        y = SCALE_Y0 + r * SCALE_RH
        c.text(20, y + 18, '%d %s' % (r + 1, name), 4, LABEL)
        for i in range(10):
            c.rect(SCALE_X0 + i * SCALE_PW, y, SCALE_X0 + (i + 1) * SCALE_PW - 1, y + SCALE_PH - 1,
                   scale_value(colour, i + 1))
    return c


PICTURES = {'matrix-%d' % n: (lambda n=n: matrix(n)) for n in MATRIX_DIGITS}
PICTURES.update({'ramps': ramps, 'shift-coarse': shift_coarse, 'shift-panel': shift_panel, 'shift-fine': shift_fine,
                 'shift-lines': shift_lines, 'look': look, 'scale': scale})


def main(argv):
    if not argv or argv[0] in ('-h', '--help'):
        print(__doc__)
        return 0 if argv else 2
    if argv[0] == '--list':
        for name, make in PICTURES.items():
            print('%-13s %s' % (name, (make.__doc__ or matrix.__doc__).strip().splitlines()[0]))
        return 0
    out, names = argv[0], argv[1:] or list(PICTURES)
    unknown = [n for n in names if n not in PICTURES]
    if unknown:
        print('unknown picture: %s (see --list)' % ', '.join(unknown))
        return 2
    os.makedirs(out, exist_ok=True)
    for name in names:
        path = os.path.join(out, name + '.png')
        with open(path, 'wb') as f:
            f.write(PICTURES[name]().png())
        print('written', path)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
