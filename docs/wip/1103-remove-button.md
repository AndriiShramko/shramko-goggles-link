# 1103-remove-button: take the program off the goggles and give the USB driver back, with buttons

Branch `lane/1103-remove-button`, base `96ac35d6` (origin/main, "Merge pull request #511"). Window only. Nothing was run
against goggles, no driver and no screen mode was changed, `n3_*` was not opened.

## Status

- [x] No button existed: `git log -S uninstall` / `-S restore_usb` over `gui/ui` is empty. Not taken out on purpose:
  `docs/wip/train-gui/lane-b.md` item 7 says only that the mockup's "Remove the receiver" card was lane A's method
  (`home.uninstall`), so lane B did not put it on its Goggles screen; lane A never did either.
- [x] A1 backend: steps, results and stop words of the two sessions (`gui/stream.py`, `gui/texts.py`), the chosen goggles
  (`gui/home.py`), who uses the goggles and Windows or not (`gui/goggles.py`)
- [x] A2 page: the card on the Goggles screen, the question, 15 languages, inline English
- [x] A3 tests with a negative control (`tests/test_gui_1103_remove.py`, numbers below)
- [x] A4 `docs/FAQ.md`
- [x] B: B-113 answer below (read only; the cause is narrowed down, not proven)
- [x] The launcher defect below is fixed (lead, 29.12.2026): the elevated copy is started with the hidden
  `--restore-usb-elevated`, handled before the one-copy guard; it keeps the check for DJI Assistant 2 and never asks
  Windows a second time. `tests/test_launcher_131.py`, the last four tests; the first fails on the old launcher.
- [x] Independent review (29.12.2026, "fix first", eight findings), all fixed, each with a test or a text:
  the chosen goggles go to the elevated copy by name (it could take the other pair); a Stop during the last checked stop
  of the removal no longer ends as "back to their own state" (`stop_receiver`, older than this lane); DJI Assistant 2
  opened while Windows asks is named instead of "unplug the goggles"; "Done" says so when Windows has no DJI driver;
  `pnputil` by its full path; the driver button waits for a choice with two pairs; two sentences after a Stop.
  Left as it is: a Yes given after the asking copy was killed runs beside a new copy (narrow; needs a killed window).
- [ ] Live, on a PC where this program set up WinUSB: the button, one Yes in Windows, DJI Assistant 2 sees the goggles,
  the next Start sets the driver up again. "Remove from the goggles" on a Goggles 3.

## Where the buttons are

Goggles screen, last card (`gg-removebox` in `gui/ui/screens/goggles.html`): "Remove from the goggles" (`home.uninstall`) and
"Give the USB driver back to DJI" (`home.restore_usb`, only where `devices().usb_restore`, that is Windows). A question
comes first (`ggl.ask`, the window's own dialog). Progress and the end result are the session card and the end card that
the Goggles screen already has at its top. Both are off while any session runs (`fieldset data-lock`) and while the
Analog panel or the Goggles -> PC tab uses the goggles (`devices().taken`); the first also until a Goggles 3 is
connected, with the reason beside it. Analog FPV kept on the goggles: the button stays and today's refusal is shown.

The result comes from the launcher's own lines (`Events.result_line`, `own_end`). A success is said only when the
launcher printed its success line and ended with code 0.

## Launcher defect found: the USB driver button works only when the program runs as administrator

Not fixed, it is outside "window only". `restore_usb()` (`shramko_goggles_link.py:1087`) without administrator rights starts
`winpnp.run_elevated(['--restore-usb'])` (`:1103`). That new copy goes through `main()` to `take_instance_guard` (`:2532`;
`--restore-usb` is in `BUSY_MODES`, `:2243`), finds the guard held by its own parent and leaves with code 3. So the person
says Yes to Windows and gets "Not changed: the step failed (exit code 3)". The console `--restore-usb` holds the guard in
the same way, so it should fail too.

- Checked with two processes and a private mutex name, not with the real program: parent holds the guard, child prints
  "Shramko Goggles Link is running in another window, so --restore-usb was not started. Close that window first." and
  exits 3; after the parent let go, the child took the guard.
- Not checked: a real run with the Windows question (it would change this PC's driver).
- The window tells the truth in this case (`py.texts.restore_failed`), it does not claim success.
- Smallest fix: a hidden flag for the elevated copy, handled at the top of `main()` before the guard, as `--bind-winusb`
  is (`:2456`; its parent holds the guard for both), and `:1103` starts that flag. Pass `--goggles` on there as well: today
  the elevated copy does not get it.

Smaller things seen in the launcher, not changed: `--uninstall` prints the same "Uninstall finished" when no file of ours
was there, so the window cannot say "there was nothing to remove"; on a time-out of the elevated copy the launcher says
nothing was changed, although that copy may still run (the window says "did not finish in time. Try again to see what
changed.").

## B-113: a 1440p 240 Hz laptop panel stutters with the switch to 1920x1080

**Which refresh the switch asks for: 240 Hz, never 60.** `choose_match` takes the 1920x1080 mode with the highest refresh
(`eyepiece-pc/web360/display.py:278`), then `aim` (`:285`) keeps the refresh the panel has now, because it is 60 Hz or
more. So with 240 and 60 in the list a 2560x1440 at 240 Hz panel gets 1920x1080 at 240 Hz: only the desktop size changes
(`SetDisplayConfig`, `:455`), the signal stays 2560x1440 at 240 Hz and the graphics card scales. If the driver refuses
that, the second try (`:703`, `:471`) is the 1920x1080 mode at 240 Hz, a new signal. The 60 Hz mode is never tried.

**What the capture does with it:** `capture_rate` (`eyepiece-pc/eyepiece_pc.py:630`, `:653`) follows the screen only at 50 and
60 Hz (`DESKTOP_PROVEN_RATES`, `:596`). At 240 Hz ddagrab is asked for 100 pictures a second. 240 / 100 is not whole, so
pictures are 2 or 3 refreshes apart, and the header of `display.py` (lines 15-19) already says that ddagrab is exact
only up to 60 Hz and that a 165 Hz laptop fell back to 50.

**But that is the same without the switch** (240 Hz, 100 asked), so the refresh alone does not explain the report. The
code changes two things with the switch:

1. The capture chain, on an NVIDIA encoder that owns the screen: `_MATCH_RUN` (`eyepiece_pc.py:4644`) lets `native_fits`
   (`:557`) choose the no-resize chain (`:902`) instead of the copy chain. The repository's own numbers for it at 100 asked
   (`:461-462`, a 1080p region of a 4K 30 Hz desktop): capture to packet p50 / p95 35 / 52 ms against 7.6 / 11.9 for the
   copy chain, and 70.2 pictures a second. It was found better live only on a 60 Hz screen, where 60 is asked. This is
   the first suspect.
2. The card scales the desktop to the panel. If the laptop's own screen stutters and not only the goggles, or if
   the panel hangs on Intel or AMD graphics, this is the suspect, because point 1 does not apply there.

**Smallest fix I would make:** in `native_fits` (`:557`), for a run that is not `--web360`, use the no-resize chain only when
the screen's refresh is in `DESKTOP_PROVEN_RATES`; else the copy chain, as without the switch. About two lines. It keeps
the switch and the 240 Hz of the panel, and does not touch the display code. It also changes NVIDIA screens that already
run 1920x1080 above 60 Hz. I would not take the 60 Hz mode instead: it makes the person's own screen slower and the
stream 60 instead of 100, against the rule in the header of `display.py`.

**Before writing it, one check without code:** the reporter sets Windows to 1920x1080 at 240 Hz by hand and streams twice,
with "Switch to 1920x1080 while streaming" on and off. The desktop is then the same, only the chain differs. Stutter only
with "on" = point 1, the fix above. Stutter in both = point 2, and this fix would not help. The log names the chain:
"no resize: the 1920x1080 screen goes to the encoder as it is" (`:1328`).

## What was run

- `tests/test_gui_1103_remove.py` (new): 52 passed. Negative control, one file at a time put back to `96ac35d6`, the rest new:
  `gui/stream.py` 21 failed; `gui/home.py` + `gui/jsapi.py` 19 failed; `gui/goggles.py` 4 failed; `goggles.html` 1 failed and
  5 errors; `shell.html` 1 failed; `docs/FAQ.md` 1 failed.
- Every `tests/test_gui*.py` (without adb, tg_, n3 in the name) and the i18n, texts, restore-usb, notices and launcher tests
  beside them: 1988 passed, 3 skipped, 57 failed, 11 errors. All 68 say "no harness output" (Edge). The same 12 files on
  the old window files: also 57 failed and 11 errors.
- Tests that read `docs/FAQ.md`, `docs/agent-map.md` or the window texts, with the contract and i18n tests: 623 passed.
- Pinned lists changed on purpose: `test_gui_contract.py` (the two methods take `goggles`), `test_window_texts_170.py` (two
  new forms), `test_gui_goggles.py` (the screen may call the two methods), `test_gui_ui_rules_b.py` (one more button).

Not checked: live goggles, a real driver step, the Windows question, the page in a real browser window (its script ran in
node on a small fake DOM), the look of the card, the 14 translations by native speakers (machine translations of mine).

## Merge note

The English texts inside `gui/ui/shell.html` are one long line. After merging with `lane/1103-window-log` take either side
and run `python scripts/sync_shell_i18n.py`.

## Cost notes

- Most turns went into tracing how the two launcher functions report their result (log lines and exit codes only) and
  into the tests of the page. Cheaper: a map entry that says where a session's end text comes from, and a shared node
  harness for the page scripts, since Edge gives no output on this PC.
