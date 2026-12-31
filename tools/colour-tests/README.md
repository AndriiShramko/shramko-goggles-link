# Colour test pictures

Pictures that answer three questions about a pair of goggles with one glance each:

1. **Which matrix do they convert a stream with** (BT.601 or BT.709), and do they read the stream's tag?
2. **Where do they draw the colour of a 4:2:0 picture**, relative to its brightness?
3. **Do they cut a strong colour**, so that its bright shades look the same?

The first readings, on Goggles 3 with firmware 01.00.1400, are in issue #199: BT.709 whatever the tag says, the colour about 2.25 px left of and 0.5 px above the brightness, and Cb and Cr cut above about 0.31 (strong red, blue, violet, magenta and pink go flat).

## Make and show them

```
python tools/colour-tests/make_pictures.py OUTDIR          # all thirteen, 1920x1080 PNG
python tools/colour-tests/make_pictures.py OUTDIR matrix-1 # only the named ones
python tools/colour-tests/make_pictures.py --list
ffplay -fs -loop 0 -i OUTDIR/matrix-1.png                  # full screen on the screen that is streamed
```

The script needs only Python's standard library. The pictures are the same bytes every time. Show a picture on a 1920x1080 screen at 100 % scale, so that one pixel of the picture is one pixel of the stream.

## The method

- **One glance, one answer.** A digit is readable or gone; a bar is straight or not. The answer is a digit or a letter, not an impression.
- **Different content per session.** `matrix-1` to `matrix-6` carry different digits, so an answer cannot come from memory.
- **First on the PC.** Send the picture through the same chain into a file, decode it, and look at the numbers, before you look into the goggles. Then you know what each answer will mean. For example:

  ```
  ffmpeg -i stream.h264 -vf "select='eq(n\,40)'" -frames:v 1 -pix_fmt yuv420p -f rawvideo picture.yuv
  ```

  The first 1920 x 1080 bytes are the luma plane, then 960 x 540 of Cb and of Cr. Pure green is Y 173, Cb 42, Cr 26 in BT.709 and Y 145, Cb 54, Cr 34 in BT.601 (limited range).
- **A full-screen picture hides the mouse pointer.** Check real content too: a fault that needs the pointer on screen does not show under a test picture.

## Which matrix: `matrix-1` to `matrix-6`, `ramps`

Three fields with a big digit each. GREY (field 190, digit 225) is the check and must always be readable. GREEN and RED have a field of 236 and a digit of 255.

| Pictures in the stream | The goggles convert with | GREEN digit | RED digit |
|---|---|---|---|
| BT.709 | BT.709 | readable | readable, faint |
| BT.709 | BT.601 | **gone**: green comes out 1.172 times, field and digit clip to 255 | readable |
| BT.601 | BT.601 | readable | readable, faint |
| BT.601 | BT.709 | readable, darker (0.845 times) | **gone**: red comes out 1.086 times and clips |

- To learn whether the tag is read, send the same pictures twice with different `matrix_coefficients`. That needs a build that can mislabel the stream (#199, session 2).
- "Gone" proves something only if the display clips above the maximum. The control is the same pictures written full range into a limited-range stream: then field and digit overflow with legal Y, Cb and Cr and the digit must go (#199, session 5; a test build).
- On Goggles 3 the red digit was readable in no session, also not with the matching matrix: a step of 19 at the top of red is too small there. Use green.
- `ramps` shows the same by counting: eight blocks from 185 to 255 in green, red and grey. A mix-up merges the top blocks of one colour.

## Where the colour is drawn: `shift-coarse`, `shift-panel`, `shift-fine`, `shift-lines`, `look`

A grey background (128,128,128), a white bar, and joined to it a green bar (0,179,0). That green has the background's luma in BT.709 (0.7152 x 179 = 128), so a BT.709 stream carries the bar in the colour planes only: where the goggles draw it is where they draw colour. The green bar is drawn K px to the right of the white one; in the panel where both form one straight bar, the goggles draw colour K px to the left of where the stream has it. On the PC first: the luma plane must be flat across the green bar, or the reading means nothing.

| Picture | What is in it | For |
|---|---|---|
| `shift-coarse` | K = -2, 0, 1, 2, 3, 4 px (panels 1 to 6); lying bars with the green part -2 to 2 px lower (panels 1 to 5) | the first reading |
| `shift-panel` | K = 2, 3, 4 (A, B, C) and one lying joint at nine places from corner to corner | is the shift the same over the panel? Change the three K in the script for another shift |
| `shift-fine` | K = -1 to 1 in half pixels (A to E) and lying joints -0.5, 0, 0.5 (1 to 3) at five places, plus fields, lines and text | a stream that already takes the shift out: C and 2 straight = right, D = half a pixel more, B = half a pixel less |
| `shift-lines` | seven rows A to G of thin lines and small text, the colour of each row moved against its brightness by -0.75 to 0.75 px (D = 0) | the same in quarter pixels, judged on thin lines |
| `look` | a green and a red field on black, thin lines and text on white | what the shift looks like on content: a white or grey stripe on the right edge of a field, a second line left of a thin line, coloured text that is hard to read |

- A stream's own colour position counts too. H.264 puts a colour sample on the left pixel of its pair, between the two rows. A converter that takes the mean of 2 x 2 px (the D3D11 video processor, swscale from RGB) is half a pixel left of that, and the reading contains it.
- Half and quarter pixels are made by blending edge pixels; the luma stays flat (the tests check it).

## The program's own chains, without goggles: `round_trip.py`

Known colours in place of the screen, the program's own encoder command, and the stream read back as BT.709. It prints how far each patch and ramp is off, per chain. The numbers of B-142 are in [docs/wip/1104-colour.md](../../docs/wip/1104-colour.md).

```
python tools/colour-tests/round_trip.py --ffmpeg PATH [--chain native] [--max-error 3]
```

The `native` chain starts our changed copy of FFmpeg when it is there (`python packaging/ffmpeg_bt709.py` makes it). `SHRAMKO_BT709=0` measures the published FFmpeg.

## Strong colours: `scale`, `check_scale.py`, `make_film.py`

`scale` has twelve rows of ten touching patches, from 10 % to 100 % of a colour: RED, ORANGE, YELLOW, GREEN, CYAN, BLUE, DEEP BLUE, VIOLET, MAGENTA, PINK, SKIN, GREY. Where a display cuts a colour, the last patches of its row merge. The answer per row is the patch from which the row looks the same (10 = all ten differ). Yellow, green, cyan, skin and grey are the check: their Cb and Cr stay small or negative, so a knee leaves them alone and their answers must not move.

```
python tools/colour-tests/make_pictures.py OUTDIR scale
ffplay -fs -loop 0 -i OUTDIR/scale.png
```

A picture that does not move can look different from one that does: the goggles' panel and the encoder treat a still picture well. Play it as a video with something small that moves (the readings below had a dot that moved every frame), and give the session its number in a corner.

**First on the PC.** Capture the scale with the native helper, the same settings as a session, and read what the stream carries, patch by patch:

```
sgl-capture-win.exe --adapter 0 --output 0 --fps 100 --bitrate 30000000 --keyint 100 --width 1920 --height 1080 ^
    --vbv-frames 2 --ref-every 1 --encoder nvenc --chroma-shift 2.25,0.5 --seconds 2 > off.sglf
sgl-capture-win.exe ... --red-knee 0.15,0.29 --blue-knee 0.15,0.29 --seconds 2 > on.sglf
python tools/colour-tests/check_scale.py off.sglf
python tools/colour-tests/check_scale.py on.sglf
```

It prints the RGB of each patch, the smallest step between neighbours, and the first patch whose Cb or Cr is above 0.305. Start the player first and wait a few seconds: a capture that starts while the player opens gets the desktop. Measured 2026-12-12 (RTX, NVENC, helper with both knees):

| Row | Without knee: Cb or Cr above 0.305 from patch | With `0.15,0.29`: top patch, smallest step |
|---|---|---|
| RED | 7 | (171,26,0), 12 |
| ORANGE | never | (220,125,0), 18 |
| YELLOW, GREEN, CYAN, SKIN, GREY | never | unchanged, 24-25 |
| BLUE | 8 | (0,59,177), 12 |
| DEEP BLUE | 7 | (1,10,156), 10 |
| VIOLET | 7 | (115,12,172), 12 |
| MAGENTA | 7 | (182,28,188), 14 |
| PINK | 7 | (176,23,128), 14 |

**Then in the goggles, blind.** Four sessions in the order on, off, off, on (or the reverse), the person in the goggles not knowing which is which; per session only the rows that merge and from which patch. The switches of the Windows app: `set SHRAMKO_NATIVE_RED_KNEE=on` and `set SHRAMKO_NATIVE_BLUE_KNEE=on` before it starts (with the native capture, `--capture=native`), or `K,C` for other numbers; without them, no knee. Set %SHRAMKO_NATIVE_RED_KNEE% and %SHRAMKO_NATIVE_BLUE_KNEE% before you start the app: it reads them whenever it starts the helper.

**The film.** `make_film.py` makes a 74 s film of nine scenes, one colour each, with a moving lit sphere and moving cloth folds from dark to the full colour (RED, ORANGE, MAGENTA, GREEN, BLUE, YELLOW, CYAN, SKIN, FIRE). A cut colour shows as a flat bright part where the PC shows shading. It answers "does it look wrong in moving pictures", the scale answers "from where".

```
python tools/colour-tests/make_film.py OUTDIR [--ffmpeg PATH]
ffplay -fs -loop 0 -i OUTDIR/film.mkv
```

Both tools need Python's standard library and ffmpeg.

Readings on Goggles 3, firmware 01.00.1400 (#199), blind, two sessions each way:

- Film: without a knee, red and magenta flat in the bright part; with the red knee, red and orange shaded; blue and magenta flat both ways (that knee does not touch Cb).
- A nine-row scale (red, orange, magenta (255,0,153), green, blue (0,51,255), yellow, cyan, skin, grey; red knee 0.25,0.33, no blue knee yet): red merged from patch 7 without the knee and about 9.5 with it, magenta 7.5 and 9.5, blue 7.5 and 8; the other rows all ten both ways. The answers of the two sessions of each kind were the same.
- The twelve-row `scale`, both knees at `0.15,0.29` against none, in the order knees, none, none, knees: with the knees every row all ten in both sessions; without, red 7.5 and 8, blue 7.5, deep blue 7, violet 8.5, magenta 8 and pink 8 in both, the six others all ten. That is where `check_scale.py` puts the first patch above 0.305 (7, and 8 for blue), within a patch.
