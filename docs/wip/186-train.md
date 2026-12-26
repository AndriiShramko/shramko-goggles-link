# Release 1.8.6 (train-186)

Worktree `C:/dev/ggl-wt/train-186`, branch `train-186` from origin/main e32c4fe1 (the 1.8.5 release merge, PR #426).
Contents: `lane/186-queue-freeze` head 6b649f23 (the picture freezes of Goggles 3; adversary SHIP; facts in
`docs/wip/186-queue-freeze.md`), and `lane/186-bridge-x264` head da5937ae (the processor as the last encoder on Integra and
Goggles 2; adversary SHIP, "Delta 4"). Template: `docs/wip/185-release.md`. No goggles, USB, adb, launcher, build or
gates in this run.

## Status

- [x] 1. Worktree and branch; `git merge --no-ff 6b649f23` (merge f762109c), no conflicts. Tests of the files it touches:
  `test_186_queue_freeze` 115 passed, `test_b006_low_fps_182` + `test_launcher_passes_tuning` + `test_native_sender`
  51 passed (30 subtests). Before that 2 of the 115 failed on this PC's default Python 3.11, on the lane's own head too,
  and passed on 3.13: the test counted on a clock finer than 15.6 ms. The program is not touched, the test no longer
  depends on the clock's step or on how quick the simulated encoder starts (3.11 and 3.13 pass, NEG OK on c1ffce3d).
  Why it matters: the release chain runs the gates with the default `python`, which is 3.11.
- [x] 2. The old wording about the freezes ("a gap in the screen capture, cause unknown") now says what PR #426 says: the
  sending queue can drop pictures that arrive in a bunch, 1.8.4 has the same queue. Places: docs/releases/1.8.5.md,
  docs/STATUS.md, llms.txt, docs/wip/185-g8.md section 6. S2 to S4 ticked in docs/wip/185-release.md.
- [x] 3. CONTRIBUTORS.md: jonkers71 #412, #413, #414 as three lines of kind `help` under "Testing and reports" (documents,
  as #411 was entered), merge day 2026-12-21; `build_feed.py` wrote the snapshot (still 75 people, 65,818 bytes),
  `--check` up to date.
- [x] 4. Leftovers of the 1.8.5 reviews, all three taken (`orchestrator/bridge_goggles2.py`, `scripts/simulate_goggles2.py`):
  - The two missing tests of B-082: an ffmpeg that ends before its picture is not started again after a Stop or a window
    close, nor with `--once`. The review's two missed mutations are caught now.
  - A link lost while the picture was on, then a session refused with d6: `SessionHeld` is armed after the first picture, not
    only after a capture end, so the same silent waits (5, 10, 45 s) and tries come before the run ends; every lost link has
    all its tries. After the last one `SESSION_HELD_END_TEXT` says what to do instead of the raw line (it stays in the
    log), in the window's 14 languages (N1 below). Nothing new is sent to the goggles, but
    after such a loss up to 3 more normal handshakes are. Not seen on goggles.
  - Each refusal that is tried again is a `session_refused` row in the jsonl (reply, attempt, wait).
  - `avi_header()` of the simulator has 0xFFFFFFFF as its open sizes; `run_engine()` passes the consent that Goggles 2 need
    since 1.6.7. All ten scenes pass with goggles-bridge f153064 (before: "Invalid AVI RIFF length", or stopped at the risk box).
  - Checks: `test_bridge_b082_capture_restart` 98 passed, the other 23 bridge files with the window steps and the hand-over
    475 passed, both with goggles-bridge f153064; NEG OK on 50623fbe's code; 8 mutations, all caught; ruff clean.
  - 809b090c: the simulated window close set the stop event and cleared it again; when the engine looked in between, the
    test failed (seen once, on the merged preview; always with 30 ms in between; the older window-close test had it too).
    The engine no longer sees that stop: 12 runs of the group four at a time and 98 passed; the 3 mutations it holds still caught.
- [x] 5. `__version__ = '1.8.6'`; README.md (status line, `## What 1.8.6 changes`), docs/i18n/README.ko.md status line, AGENTS.md,
  llms.txt, docs/STATUS.md (line 3, `## What 1.8.6 changes`), docs/releases/1.8.5.md (the d6 item points to 1.8.6),
  docs/releases/1.8.6.md as a draft: "up to 75 pictures a second", 100 unchanged, numbers from simulation, live check not run
  yet. The places for the other lane were filled in step 7.
- [x] 6. Plan of the live check, `docs/wip/186-g8.md`, both lanes in one session. The hold tool `tests/u186_hold.py` knew only a
  source run and would have found no ffmpeg of the installed program; it takes both now (test with a stand-in for psutil;
  not tried on a running installer).
- Tests after steps 5 and 6: the docs and version selection of the last train 314 passed, 6 skipped; `test_186_queue_freeze` (116
  now) and `test_start_notice` 128 passed; the other touched files with community, window texts, B-084 and 185_safety 285
  passed. Links: 0 missing.
- Merge preview, 22.12: `git merge-tree` of 809b090c with `lane/186-bridge-x264` 53479df6: no conflicts. On that merged tree
  `test_bridge_186_x264`, `test_window_texts_170` and `test_bridge_launcher` 145 passed, `test_bridge_b082_capture_restart` 98 passed.
- [x] Live plan again (22.12, lead): the person is asked once: both goggles on USB, rehearsal, one phone film at 0:07, free after about
  15 min; the checks that need no goggles come before he is called, everything unattended after the film. Order of
  the whole check with times (about 2 h 20 min) in `docs/wip/186-g8.md`; the switch `SHRAMKO_BRIDGE_X264` of the bridge lane
  (341f2d0b) in the four runs of the film, read from the code by the built program too (not run). The
  load check for the step-down in a session is out again: that step-down leaves the bridge lane (22.12, lead).
  - Film tool `tools/latcam/`: `film_show.py`, `film_read.py`, `light_delay.py` (the measuring part of the December stand,
    `origin/wip/latcam-stand-analyzer`). `tests/test_186_film.py` 23 passed (78 s, skips its film part without numpy); 12
    mutations, 11 caught at once, the 12th (delays near zero kept) by a test added for it. A drawn film file with "30" as its
    speed read to the end; two films of 05.12 give the old tool's numbers (83.5 and 87.7 ms), the third is refused as then.
  - Found on the way: in the first of those films 18 of 60 changes have no delay (the stream had ended). Without them it is
    89.8 ms, so "84-88 ms" in docs/releases/1.6.0.md is rather 88 to 90. Those notes stay as they are
    (lead); the value to compare with is in `186-g8.md`, section 2.
- [x] N1 of the second reader (`C:/dev/ggl-wt/186-train-review.md`, SHIP): `py.texts.session_held_end` in all 14 languages, with the
  Start button's own word. NEEDS NATIVE CHECK: the key in cs, de, fr, hu, id, it, nl, pl, pt-BR, ru, tr, uk, zh-Hans is a machine
  translation. Window text, i18n and B-082 files 232 passed, 46 skipped (no goggles-bridge beside this tree); NEG OK.
- [x] N2 of the second reader: `scripts/build_onefile.ps1` builds with Python 3.13 only (`SHRAMKO_PY`, else `py -3.13`, never the `python`
  of the PATH) and stops with a message otherwise; `packaging/python_pin.py` checks the interpreter before PyInstaller, in the
  spec too, and the Python inside the built program after it. Both 1.8.5 builds hold python313.dll by this check. The lead's
  `build_release.sh` runs this script with `SHRAMKO_PY`, so it gets all three checks without a change (its log names them).
  Tests with a stand-in for the interpreter, nothing was built: `test_python_pin` 13 passed, with the ten other files that read
  the spec or the script 213 passed, 3 skipped; NEG OK; 5 mutations, 4 caught, the 5th by a case added for it.
- [x] 7. `git merge --no-ff da5937ae` (merge 713eef67): one conflict, the generated line of `gui/ui/shell.html`, written again by
  `scripts/sync_shell_i18n.py`. The marked places are filled: docs/releases/1.8.6.md, README.md, docs/STATUS.md, llms.txt, FAQ, and
  the line on graphics cards in seven translated READMEs. The words the program says at 60, 45 and 30 are those of
  `film-runs.example.json`.
  - One test failed once on the merged tree (`test_the_wait_ends_at_once[mini-stop_later]`, two runs side by side) and was explained:
    the simulated engine restarts a silent capture after 0.7 s, and on a busy PC that came before the test's lost link. With that delay
    forced, 20 tests fail in the same way, among them the window test under "Watch". Test only: no silence counts until the link is
    lost. 59 of 59 pass with the delay forced.
- [x] 8. Gates, security check and build of 2e802f5e (22.12). Fast gates 6 run, 0 failed. The whole suite in 6 parts side by side:
  9488 passed, 218 skipped, 1456 subtests, 0 failed, 693 s; the bridge files with goggles-bridge beside them 1338 passed, 2 skipped;
  the test files of this train on Python 3.13 598 passed, 79 skipped. Whole diff against main: no secret, serial or user path, no new
  network or shell call. Installer `C:/dev/ggl-wt/builds/build-2e802f5/ShramkoGogglesLink-Setup-1.8.6.exe`, 63,663,282 bytes, SHA-256
  ef794bf61fff4725e7de568a63c835e4fb41e953f8a765d87a76cebe260bbc60, Python 3.13.3, selfcheck PASS. Against the 1.8.5 build: 1088
  entries in both, none added or removed; ffmpeg.exe, both eyepiece_bridge, native_sender, adb.exe, python313.dll and the licences the
  same; changed are only the texts and pages of the window and six modules of ours, all from this train's commits.
- [x] The block of the live plan without goggles: dry run 4 of 4 ok; test screen at 1920x1080, 60 Hz fills the screen, 421 motion
  frames (420 planned); the built program waits as expected. It found a fault in `film_show.py`: the built program has a console of its
  own, the driver's Ctrl+Break never got there and it stayed open. Now the driver sends Ctrl+C into that console (2 tests, NEG OK, run
  again with the built program: ended, nothing left). The driver is not in the installer: the build stays the one of 2e802f5e.
- [x] 9a. Draft PR #444, CI green on bd277c9a (both gates). Live check run without a person, 22.12 22:41 to 23.12 02:04: verdicts
  and numbers in `docs/wip/186-g8.md`. Texts corrected: there is no "60 setting", the program knows 50, 100 and Auto.
- [x] 9b. The open points of the check are decided (23.12, `docs/wip/186-g8.md` section G): a true bunch of pictures on Goggles 3, from
  source, 0 of 32 stops against 32 of 32 with 1.8.5; first picture 60+60, slow starts 5 against 8. Still open: the Integra
  picture was not seen by anybody. The lead releases this build.

## Release run (`release.md` sections 0 to 4a; section 5 is the lead's)

- [x] S1. Docs only: the draft mark is gone; README.md, llms.txt and docs/STATUS.md say what the finished check says. README.md also
  said 60 fps for the processor on Goggles 3: the code runs it at 50 (`SOFTWARE_FPS`); the translated READMEs still say 60.
- [x] S2. CI green on this head; second security look at the whole diff; PR #444 ready and merged; code of `main` = code of 2e802f5e
  outside docs, tests and `tools/latcam` (not in the installer); tag v1.8.6; GitHub release without the installer.
- [x] S3. Site: set_release 1.8.6, lacks 1.8.5, the "Encode" text, build, checks, deploy; verify-live, outside_check, form_health; commit.
- [x] S4. Update feed serial 26, latest 1.8.6, safety false; community.json rebuilt; both read back.
- S2 to S4 are done after this commit; their results are in `C:/dev/ggl-wt/logs-186/release-progress.txt`.

## Watch

- `test_the_window_shows_the_wait_not_virtual_flight[mini-de]` (a window test from 1.8.5) failed once in the second reader's run, with six
  test runs at the same time. Explained and fixed in step 7: the race in the simulated engine.
- The Integra left USB by itself after about two hours in the check of 1.8.5 (22.12, 14:50). The rest
  of the Integra comes right after the film for that reason.

## Later

- The run log's row "settings BridgeSettings(... fps=60 ...)" and goggles-bridge's "starting" row say 60 when the processor sends 45 or
  30 (lane 186-bridge-x264, "Delta 4"). The start line and the window are right: read the start line in a report.
- `check_settings()` never sees the command at 45 or 30 (same review): it runs before the rate is chosen.

## Cost notes

- Train worker (22.12): the most turns went to tests that depend on timing: two of the lane and one of step 4 (Python 3.11's
  clock, encoder start, a set-and-clear of an event). Cheaper: a lane runs its new tests on the Python of the gates (3.11 here)
  and four at a time before it says ready; an own folder in the shared scratchpad from the start.
- Film tool (22.12): the most turns went to finding the December camera tool and where its published numbers came from (a branch
  never merged, films in three folders). Cheaper: the live-check report of a number names its tool, its commit and its files.
- Gates and build (22.12): most turns went to waiting for the parts of the suite. Six parts took 693 s, one process 3758 s for 1.8.5:
  keep `C:/dev/ggl-wt/logs-186/chain.sh`. Cheaper: run the built program under a new test driver before the driver is called done.
- Live check (23.12): most turns went to waiting for runs and to repeating what my own scripts spoiled (a second script closed the
  game, a variable name used twice, a hold tool that makes no bunch, a rate the program does not know). Cheaper: one script for all
  parts, each new tool tried on 1.8.5 first (it must fail there), and the rate read in the log before a run counts.
- Second night (23.12): most turns went to reading how the installed program picks its ffmpeg, and to waiting. Cheaper: ask the bench
  guard about the planned start first, write recordings to a drive with free space, and check before each run that the goggles answer.
- Release worker (23.12): most turns went to checking one number of the site's text against the code and to sentences that said "not
  shown on goggles" in five places. Cheaper: the numbers of a live check in one file, the other texts link to it.
