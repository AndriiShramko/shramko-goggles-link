# Lane u164-fix: CI flakes of the web360 selftest, a clear "adb did not start" (lead 32, 06.12)

Base `train-164`. Owned files: `scripts/web360_selftest.py`, `tests/test_web360_selftest.py` (and only the test
pages/fixtures they load), `orchestrator/deploy_goggles3.py` (`find_adb` and its message only), the GUI text for that
error if the GUI maps it (i18n en/ru/uk/pl/tr keys), new tests. Rules: `docs/wip/train-plan/00-common.md`; code map
`docs/agent-map.md` (`orchestrator/deploy_goggles3.py` is over 30 KB: `grep -n "^def \|^class "`, then the slice).

## Items
1. F1a `tests/test_web360_selftest.py::test_pass_deovr_like_page_direct_hook`: on hosted Windows (software GPU) once
   reported adapter 'deovr-gyro (fallback)' instead of 'deovr-direct' (CI 06.12, PR #189 head 419d7f5; the other
   windows run of the same commit and the local run passed). Cause per lead 31: the local DeoVR-like page's direct
   hook is looked for within a fixed time. Make the detection wait on the page's state (the hook is present / the
   page says it is ready), with a generous upper bound; the product's adapter choice on a real page must not get
   slower in the normal case (say how you checked). If the time-out is in the product (`eyepiece-pc/web360/`), write
   it in Status and stop before changing product code: the lead decides the owner.
2. F1b P0 selftest (`scripts/web360_selftest.py`, headless) DeoVR "driver off" 0.0503 deg against a 0.05 bound (re-run
   0.0252). Find what "driver off" measures (the negative control: with the driver off the view must not follow),
   measure its spread over at least 10 headless runs (script, results to a file), and set a bound from that spread
   with margin, while a real "driver on" still fails that check. Numbers in Status.
3. F2 `find_adb` (orchestrator/deploy_goggles3.py): today any failure of every candidate ends in "adb not found; set
   SHRAMKO_ADB or install platform-tools". Reports A-20261206-0002/0003 (1.6.2 installed, stock Goggles 3, Windows
   11 24H2) got it on a PC where the installer puts adb.exe next to the program, so the bundled adb was missing or did
   not start (antivirus quarantine is the usual cause). Keep the candidate order and the chosen adb unchanged; collect
   per candidate why it failed (missing file / OS error text / exit code); when the bundled one is expected (frozen
   build) and failed, end with one clear line naming its path and the reason, and what to do (restore it from the
   antivirus quarantine or reinstall; the folder may need an antivirus exception), and put the per-candidate reasons
   in the run log (the report carries the log). Tests: missing file, file present but failing, success path unchanged;
   negative control against the old code.

## Status
- [ ] F1a
- [ ] F1b
- [ ] F2

## Cost notes
