# Colour test pictures

Pictures that answer two questions about a pair of goggles with one glance each:

1. **Which matrix do they convert a stream with** (BT.601 or BT.709), and do they read the stream's tag?
2. **Where do they draw the colour of a 4:2:0 picture**, relative to its brightness?

The first readings, on Goggles 3 with firmware 01.00.1400, are in issue #199: BT.709 whatever the tag says, and the colour about 2.25 px left of and 0.5 px above the brightness.

## Make and show them

```
python tools/colour-tests/make_pictures.py OUTDIR          # all twelve, 1920x1080 PNG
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
