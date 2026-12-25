# Live A/B of #371: the colour position on the copy chain, Goggles 3

**Not run.** #371 changes the default picture of everyone whose screen goes through the CPU copy chain, so 1.8.7 does not ship
it without this check. The numbers it uses (2.25 px left, 0.5 px up) are one person's reading on firmware 01.00.1400 (#199).

What must be answered: with the shift the coloured parts stand where the grey ones stand, and nothing else gets worse.

## Before the person is called (no goggles, about 10 minutes)

1. Lock `C:/dev/.goggles-lock`. SHA-256 of the candidate. PC screen 1920x1080, 100 % scale, 60 Hz.
2. Pictures: `python tools/colour-tests/make_pictures.py C:/dev/ggl-ab shift-coarse shift-fine shift-lines look`. Open each full
   screen once: it fills the screen, no mouse pointer on it.
3. The order of the two sides, drawn by the PC and kept from the person: three pairs, for each pair a coin (`secrets.choice`).
   Write it to `C:/dev/ggl-ab/order.txt` and do not show it.
4. The two sides are the same candidate, both on the copy chain:
   - **with:** `<candidate>.exe --cli --capture=gdigrab --once`
   - **without:** the same line with `SHRAMKO_NATIVE_CHROMA_SHIFT=off` set for that process only.

   In the log of each run: the grabber is `gdigrab`, and no line "colour position: this ffmpeg cannot move the colour". That
   line on the "with" side means the check did not test anything.

## With the person (one call, about 12 minutes)

Goggles 3 on USB, on. The person only looks and says a letter or a digit; the PC starts, stops and changes the pictures.

| Step | Picture | Question | Expected with | Expected without |
|---|---|---|---|---|
| 1 | `shift-coarse`, both sides in the drawn order | In which panel do the white and the green bar form one straight line? | panel 2 (0 px) | panel 4 (2 px), perhaps between 4 and 5 |
| 2 | `shift-fine`, both sides | The same, A to E, and 1 to 3 for the lying bars | C and 2 | none straight, all bars off to one side |
| 3 | `look`, both sides, three pairs | Which of the two has cleaner coloured edges, first or second? | named in 3 of 3 pairs | |
| 4 | the PC desktop with coloured text, then a game, 1 minute each, "with" only | Anything wrong: colour fringe, flicker, wrong colours? | nothing | |

Grey and white must look the same on both sides: the shift moves colour only.

## Without the person, goggles still on

5. Default start (no `--capture`), 1 minute. Write down the chain the log names. On a zero-copy chain (NVENC, `scale_d3d11`,
   `vpp_qsv`) `shift-coarse` still shows the old offset. That is the known limitation, not a failure.
6. Cost: "with" and "without" for 3 minutes each at `--fps=100` on the copy chain; compare pictures a second and the delay lines.
   On this PC, without goggles, the filters took 0.2 to 0.9 ms more for each picture (FFmpeg 9.1, 1920x1080). Fail: more than
   3 pictures a second lost.
7. Stop, `--uninstall` not needed. The goggles show DJI's screen again, the log says the stop finished. Free the lock.

## Verdict

- **Keep** when step 1 and step 3 are as expected and steps 4 and 6 are clean.
- **Take it out** when "with" is not better or something is worse. The set is two commits, newest first:

      git revert <"Colour position on the copy chain: checked once on the ffmpeg in use (#371)">
      git revert -m 1 <"Merge pull request #371 from TN000 ...">
      git cherry-pick 3d8e3825        # the unrelated test_simcaps fix of the same pull request stays

  Then drop the paragraph "Colour in its place" from `docs/releases/1.8.7.md` and the line for #371 in `CONTRIBUTORS.md`
  (run `python -X utf8 tools/community/build_feed.py`).
- Firmware other than 01.00.1400 at hand: run step 1 there too and write the panel down; no reading exists for them.
