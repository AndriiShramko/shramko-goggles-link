# Lane 171-native: TN000's native helper and sender series

Branch `lane/171-native` from `origin/train-171` (fb36995). Rules: `docs/wip/train-plan/00-common.md`. Register rows:
`docs/wip/train-plan/171-tasks.md` (native + encoder). Intake rules: vault skill `pr-intake` (merge commit of the PR
head unchanged, no rebase, no squash; our fixes as separate commits after).

Owner's words (register, 13.12): "#343, #310, #311, #312, #313, #314, then #320 (review owed first), #315 (rebased on
#314), ... Rig A/B for the stream-changing ones." How this lane meets it: each PR head merged `--no-ff` in that order
after its diff was read line by line; the tests the change touches run on the merge; the A/B the lead runs on goggles
is listed below. Reply drafts for the lead: `U:/Temp/goggles-video/intake/1313/r-native-<N>.md`.

## Files this lane owns

- `eyepiece-pc/eyepiece_pc.py`, `eyepiece-pc/native_sender.py`
- `windows-native/sgl-capture-win.cpp`, `windows-native/README.md`
- `tests/test_native_sender_win.py`, `tests/test_native_screen_rhythm.py`, `tests/test_native_key_pictures.py`,
  `tests/test_native_colour.py`, `tests/test_native_late_alone.py`, `tests/test_native_no_screen_note.py`,
  `tests/fake_native_helper.py`, `tests/test_native_synthetic.py`, `tests/test_native_red_knee.py`,
  `tests/test_native_blue_knee.py`, `tests/test_native_key_asked_again.py`, `tests/test_nvenc_refs0.py`
- `docs/ARCHITECTURE.md` (one sentence of #320 only)
- `tools/colour-tests/README.md`, `tools/colour-tests/check_scale.py`, `tools/colour-tests/make_film.py`,
  `tools/colour-tests/make_pictures.py`, `tests/test_colour_tests_strong.py`
- `docs/wip/171-native.md`

## Credit

All nine PRs: TN000 (commits authored as `TNO <95405751+TN000@users.noreply.github.com>`, the noreply address, so
GitHub links them). #343 cites jonkers71's report in #322 (credit as tester).

## Status

- [x] 0. Threads and diffs read (all nine), security scan: regex over every added line (exec, network, obfuscation, hidden Unicode 0, skips, agent text), no forbidden file touched (`.github`, `.claude`, conftest, pins, packaging, scripts: 0); every code and test hunk read; README prose of #314, #315 read by the regex and skimmed
- [x] 1. #343 merged (fa897c8): `tests/test_native_sender_win.py` 25 passed. Test-only; `late-dropped 0` kept, its clock made lenient (`FRESH_PERIODS` 1000) and a count assertion added (helper wrote <= received + 3). jonkers71 found the assertion in #322 (recovered traceback, 13.12)
- [x] 2. #310 merged (b03a3ab, clean): `tests/test_native*.py` (8 files), `test_step_policy.py`, `test_nvenc_refs0.py`, `test_stream_guard.py`: 227 passed, 16 skipped (built helper or ffmpeg with libx264; see the run with SHRAMKO_FFMPEG below)
- [x] 3. #311 merged (55f0d33 on b03a3ab, clean): native + sender tests (8 native files, step_policy, nvenc_refs0, stream_guard, sender_options, au_framing, latency_stats) 276 passed, 10 skipped (all: built helper). From here PATH carries the Shutter Encoder ffmpeg, so the libx264 tests run
- [x] 4. #312 merged (700403a, 58942b7, clean): native + sender tests 248 passed, 10 skipped (built helper)
- [x] 5. #313 merged (5505e04, clean): `test_native_synthetic.py` + `test_native_helper_lines.py` 86 passed, 17 skipped (built helper: its 7 new option cases run only against a build, the lead's G7 or CI)
- [x] 6. #314 merged (dfa732a): conflicts with #311 resolved in the merge commit by keeping both sides (`native_sender.py`: `key_picture_bytes`/`KeyRequests` and `red_knee`/`blue_knee`; `native_command(..., key_bytes=0, key_ms=0, red_knee='', blue_knee='')`, key options then knees; `sgl-capture-win.cpp` start line: the knee text in `shift`, the key text in `keys`). Native tests + `test_colour_test_pictures.py` 247 passed, 17 skipped (built helper); ruff clean. Default output: the PR's tests pin it at command level (no `--red-knee`/`--blue-knee` unless the switch is set) and at shader level (off = K = C = 0.5, the knee lines do not run); pixel level needs a build (lead, list below)
- [x] 7. #320 merged (ac46a87, clean): `test_nvenc_refs0.py` + `test_native_sender_win.py` 47 passed. Compared with the 1.7.0 path: the check `one_reference_frame` (max_num_ref_frames <= 2, 1 active reference) is unchanged and still reads every retry stream; #320 only adds `-dpb_size 1` next to `-refs 0` in the retry and in the sessions it allows (`nvenc_refs0()`). The ffmpeg we ship (gyan 9.1 essentials, `packaging/licenses/ffmpeg-SOURCE.txt`) lists `-dpb_size` for h264_nvenc (checked with `-h encoder=h264_nvenc` on the Shutter Encoder ffmpeg of the same line); an ffmpeg without it fails the retry and falls back as before
- [x] 8. #315 merged (782af1c on dfa732a, clean; only its own commit comes in, #314 is already merged): `test_colour_tests_strong.py`, `test_colour_test_pictures.py`, both knee tests and every test naming `colour-tests`: 49 passed. Its red windows check is not a test failure: the CI log (run 49012299346) ends `G4 FAIL rc=124 1800.1s tests/test_web360_sites.py::test_deovr_gyro_fallback_on_local_page`, the 1800 s limit of G4 on the windows runner (same as the #290 merge on 11.12, which TN000 named); #314 on the same image took 33 min and passed. Fix is ours, not the PR's: R5 of the register (G4 timeout 3600 s), request to the lead
- [x] 9. #346 merged (6d02717, clean): native + sender + refs0 tests 297 passed, 17 skipped (built helper). Checked with #311: the queue's `on_need_idr` is `control.idr` directly (`eyepiece_pc.py` session, native branch), not `KeyRequests`, so the 1 s gap of #311 does not swallow the second request; pause end also calls `control.idr()` directly
- [x] 10. Reply drafts for the lead (nothing posted on GitHub): `U:/Temp/goggles-video/intake/1313/r-native-<N>.md`
  for all nine; #320's draft is the review owed since 13.12 00:18 (comparison with the 1.7.0 `-refs 0` path); #314's
  also answers TN000's 12.12 measurements in #199; #311's asks one question (60 s without a key picture when a decode
  error is not reported).
- [x] 11. stage_check `--run` over the whole lane diff (base `origin/train-171`, head fd1a0e4, log
  `U:/Temp/goggles-video/intake/1313/native-stage-check.log`): "changed names 61, removed text fragments 3; test files
  that name them: 354 / files outside the lane: 0 / removed assert/raises lines in tests that existed at the base: 7 /
  Co-Authored-By kinds in origin/train-171..: 2 / pytest on the touched files (exit 0): 5474 passed, 69 skipped in
  2035.26s / STAGE FLAGGED". Each flagged line explained:
  - The 7 removed asserts are TN000's, each replaced by an equal or stronger one in the same commit:
    `test_native_colour.py:30` and `test_native_sender_win.py:79` (#311) compare the whole command as before, now with
    `--keyint 0` and `key_ms=NATIVE_KEY_SAFETY_MS`, the new native command (equal); `test_nvenc_refs0.py:101, 158, 166,
    175, 213` (#320) keep every old condition and add `-dpb_size 1` present (retry, log line) or absent (`-refs 1`,
    other encoders) (stronger).
  - Co-Authored-By `Claude Fable 5.2` on fa897c8 (#343) and 6d02717 (#346): trailers in TN000's own commits, kept
    unchanged by the intake rule (merge the head as it is); all our merge commits carry the prompt's trailer.
  - The 69 skips are not itemized by stage_check. This worktree has no `_upstream/goggles-bridge`
    (`fetch_upstreams.ps1` not run), so goggles-bridge tests among the files named for the generic `session` may be
    among them: not verified here, covered by the lead's G4. Skips in the native and sender files: only "needs the
    built sgl-capture-win.exe" (17).
- [x] 12. Independent review (13.12): SHIP, no finding. Default Windows path (no `--capture native`) unchanged but for #320's `-refs 0 -dpb_size 1` on a card that refuses `-refs 1` (on purpose); FreshQueue's late-alone and ask-again rules and KeyRequests act only with the native helper (`on_need_idr`/control None otherwise). Negative control per test file against origin/train-171 (sources swapped in a temporary worktree): 12/12 NEG OK (red/blue knee and colour-tests files fail at collection: new names). stage_check `--run` with SHRAMKO_GOGGLES_BRIDGE at the pin f153061 and SHRAMKO_FFMPEG set: "pytest on the touched files (exit 0): 5491 passed, 52 skipped in 2020.30s", files outside the lane 0; skips from the junit file: none for goggles-bridge, needs_upstream, SHRAMKO_FFMPEG or moderngl (17 built helper, 27 POSIX/Linux/macOS paths, 1 numpy absent in test_world_screen, 4 opt-in guards, 2 AMF/QSV absent, 1 Linux launcher); the FLAGGED lines are step 11's 7 asserts and 2 trailer kinds, confirmed. Logs: `U:/Temp/goggles-video/intake/1313/review-native-{stage-check.log,junit.xml,neg.log}`
- [x] 13. Goggles-safety adversary (13.12): **HOLD**, one major finding, fixed in step 14 (the adversary does
  not fix). Failing test + the one-line fix as a patch: `U:/Temp/goggles-video/intake/1313/adv-pan-fresh.patch`
  (new test fails on HEAD with `{60}`, passes with the fix; `test_native_screen_rhythm.py`, `test_native_late_alone.py`,
  `test_native_key_pictures.py` with the fix: 50 passed). Findings:
  - major | `eyepiece-pc/eyepiece_pc.py:2738` | a native **pan** session builds FreshQueue with `fresh_fps()` (the
    screen's rate) although the helper's screen rule and `rc_fps` are off in pan (`!pan`, `!(o.pan_ppd > 0)` in
    `sgl-capture-win.cpp`): on a 60 Hz screen "late" becomes 33 ms instead of 20 ms at 100 fps (16.7 ms at 120 fps)
    in the head-tracked mode, without a flag; the A/B table says "pan unchanged" | `if is_native and not native_pan`,
    and the patch's test `test_a_native_pan_session_counts_late_with_the_streams_rate`.
  - minor | `eyepiece_pc.py` FreshQueue.pick (#346) with `--keyint 0` (#311) | when the second key picture of a wait
    is dropped as late too, nothing asks again (pinned by `test_once_in_a_wait_and_the_restart_rule_counts_as_before`):
    recovery is the pipeline restart after 2 s and 2 GOPs of pictures (a helper restart), not 1.7.0's key picture
    every fps pictures | lead decides: re-ask at most once per `KEY_REQUEST_GAP_S` while the wait lasts; G8 row #346:
    count `no keyframe after dropping late frames, restarting the pipeline` lines.
  - minor | `eyepiece-pc/native_sender.py:56` | the comment puts the sender's own late drop and the pause end under
    "at most one request in KEY_REQUEST_GAP_S"; both call `control.idr` directly (on purpose, step 9) | fix the comment.
  - minor | `native_sender.py` `_knee` | the `'%g,%g'` text can be one the helper refuses (`0.29999999,0.3` ->
    `0.3,0.3`; `1e-50,0.3` -> K 0 as a C float): the helper exits at start, against "a typing mistake cannot stop a
    session" (testers' env switch only) | re-check 0 < K < C <= 0.5 on the formatted text.
  Invariants checked, no finding: key requests from the reader (EP_NEEDKEY, `dropped` rise, the receiver's log line,
  0.3 s silence) at most 1/s (`KeyRequests`, under a lock), the queue's at most 2 per wait, the helper keeps one
  `want_idr` flag (requests coalesce, at most one IDR per picture); no new unbounded queue (`goggles_log` 200,
  `control.sent` 32, a late picture goes out alone only with nothing newer and never in an IDR wait); SGLF records and
  the helper start line regex (`capture output \d+ of `) unchanged; knee output stays in Cb/Cr 16..240; a `--key-bytes`
  key picture is at most 4/3 of the budget (rounding of `lowDelayKeyFrameScale`), 600 KB at 50 fps, under the 1 MiB
  `IDR_CAP_BYTES`; `rc_fps` VBV at 60 Mbit (autotune `MAX_MBIT`), 2 pictures, a 20 Hz screen: 750 KB; without
  `--capture native` nothing changes but #320 on a card that refuses `-refs 1` (`-dpb_size 1` only in the checked retry
  and its sessions; `one_reference_frame` still reads the stream); knees off unless the env switch is set. Nothing runs
  on goggles; no adb, USB or device code in the diff. Security over all 2044 added lines: hidden Unicode 0, no agent
  text, no exec/eval/shell/network in product code (tests: `socket.socketpair`, `subprocess` with lists; colour tools:
  ffmpeg with lists), no forbidden file; the helper source changed (`user32.lib` for the read-only
  `EnumDisplaySettingsW`), so "needs build" (G7). Not verified: what the receiver's `dropped` counts (the eyepiece
  receiver source is not in this repo): if it also counts display skips, a key picture a second, the 1.7.0 rate (G8
  row #312); C++ not compiled (G7). stage_check: code identical to fd1a0e4 (only this file changed since), so the
  reviewer's `--run` (5491 passed) stands; this commit ran stage_check without `--run` (log
  `U:/Temp/goggles-video/intake/1313/adv-stage-check.log`): "changed names 61, removed text fragments 3; test files
  that name them: 354 / files outside the lane: 0 / removed assert/raises lines: 7 / Co-Authored-By kinds: 2 / STAGE
  FLAGGED", the same lines step 11 explains.
- [x] 14. Fix of step 13's major finding (14.12): `eyepiece-pc/eyepiece_pc.py` session builds FreshQueue with
  `fresh_fps(fps, display_mode(display))` only `if is_native and not native_pan`, else `fps` (comment says why).
  Confirmed against the helper first: `sgl-capture-win.cpp:2194` `screen_rule = screen_hz && screen_hz < fps && !pan`,
  `:1992` `rc_fps` returns `want` when `o.pan_ppd > 0`, so in pan mode pictures come at up to `--fps`. New test
  `tests/test_native_screen_rhythm.py::test_a_native_pan_session_counts_late_with_the_streams_rate` (from the
  adversary's patch `U:/Temp/goggles-video/intake/1313/adv-pan-fresh.patch`, applied as is): negative control against
  cc7bf50 with `eyepiece_pc.py` swapped: NEG OK (`assert ([60] and {60} == {100}`), log `fix-pan-neg.log`.
  `test_native_screen_rhythm.py`, `test_native_late_alone.py`, `test_native_key_pictures.py`,
  `test_native_sender_win.py`: 75 passed; ruff clean. The A/B table's "pan unchanged" (#310) is now what the code
  does. The adversary's three minor findings are left to the lead (not part of this fix stage).
  stage_check `--run` (SHRAMKO_GOGGLES_BRIDGE at f153064, log `U:/Temp/goggles-video/intake/1313/fix-pan-stage-check.log`,
  junit `fix-pan-junit.xml`): "changed names 61, removed text fragments 3; test files that name them: 354 / files
  outside the lane: 0 / removed assert/raises lines in tests that existed at the base: 7 / Co-Authored-By kinds in
  origin/train-171..: 2 / pytest on the touched files (exit 0): 5482 passed, 62 skipped in 1987.28s / STAGE
  FLAGGED": the 7 asserts and 2 trailer kinds are step 11's. Skips from the junit file: none for goggles-bridge,
  needs_upstream, SHRAMKO_FFMPEG or moderngl; 10 were "ffmpeg not on PATH / with libx264" in this shell
  (`test_native_synthetic` 6, `test_idle_dim` 2, `test_health_pause` 1, mac-app `test_gl_picture` 1): those files
  rerun with the Shutter Encoder ffmpeg on PATH: 114 passed, 17 skipped (15 built helper, 1 Linux launcher, 1 numpy
  absent in `test_world_screen`), log `fix-pan-ffmpeg.log`. The rest as step 12 lists. Not live-verified: a pan
  session on a 60 Hz screen at `--fps 100` (G8 row #310, "one pan-mode session": late pictures 0 as in A).
- [x] 15. Second round of the adversary on step 14 (14.12, read-only but this file): **SHIP**, the major finding is
  fixed, no new finding. Checked: 08412bf changes only `eyepiece_pc.py` (one condition + comment), the new test and
  this file; `native_pan` (`is_native and args.pan`, session start) is exactly when the helper gets `--pan`
  (`pan_ppd=args.pan_ppd`, default 38 > 0), and the helper's `screen_rule` (`:2194`, `&& !pan`) and `rc_fps`
  (`:1992`) are off then, so `fps` is the right rate; outside pan the queue is unchanged. Rerun here: the four
  native files 75 passed, ruff clean; negative control of the new test against cc7bf50 (`eyepiece_pc.py` swapped):
  NEG OK (`assert ([60] and {60} == {100}`), log `U:/Temp/goggles-video/intake/1313/r2-fix-pan-neg.log`. Step 14's
  stage_check log and junit confirmed: 5482 passed, 62 skipped, failures 0, errors 0, no goggles-bridge or
  needs_upstream skip; ffmpeg rerun 114 passed. This commit changes only this file, so stage_check ran without
  `--run` (the code is the one step 14 ran). The three minor findings of step 13 stay with the lead.

No PR was left out: all nine came in; only #314 had conflicts (with #311), resolved in its merge commit. One fix
commit of ours (step 14, the adversary's major finding) with its own test and negative control; the PRs' own tests
ran on the merged tree.
Findings for the agent-text scan: none (the PR bodies name their agent in a section "Agent", data only).

### Rig A/B for the lead (G8; I touch no goggles)

A = the 1.7.0 release exe; B = the train build with this lane, its helper rebuilt (`windows-native/build.ps1`, part of
G7: #310, #311, #313, #314 change `sgl-capture-win.cpp`). Goggles 3, `--capture native`, `SHRAMKO_RX_METRICS=1`, 100 s
each, the same screen content; then every other goggles on USB as G8 says.

| PR | What to measure, A against B | Expected with B (TN000's numbers) |
|---|---|---|
| #310 | `--fps 100` on a 60 Hz screen, a 60 fps video in a window, the pointer moving: pictures a second, late pictures, `push_frame vop#0: -1001` lines, gaps p50/p95 from the session log; `--fps 50`: pictures a second; helper start line; one refresh-rate change during a stream (a game switching mode); one pan-mode session | about 60/s instead of 62-81, late 0 instead of ~10, -1001 lines 0; 50.0/s; start line ends `screen 60 Hz`; a `screen now N Hz (was M Hz)` line and no restart; pan unchanged (the rule is off in pan) |
| #311 | key pictures in 100 s on a still screen and with a video; the owner's eye: a twitch each second or not; recovery: after a `waiting for next keyframe` line, a `dropped` rise and the end of a pause, time to the next key picture; the window's buffer of 1 picture (`--vbv-frames 1`): key picture size and late pictures after it | 1-3 key pictures instead of ~55; no twitch; a key picture within ~20 ms of the line or counter, ~0.3 s into silence; no picture frozen longer than 1 s; key picture ~225 KB at 100 fps with no late picture behind it |
| #312 | late drops and the receiver's `dropped` counter in 100 s; the PC display really off (or asleep) for 15 s during a session | late drops 0 (was ~11, each followed by a key picture), `dropped` 0; exactly one log line `native capture: no new desktop frame for N s. ...`, none while the screen moves (not tried by the author) |
| #314 | switches unset: the stream is the 1.7.0 one (start line without `red knee`/`blue knee`; the 12-row `scale` picture of `tools/colour-tests` decoded by `check_scale.py` from the helper's `--out` file gives the same values A and B); then `SHRAMKO_NATIVE_RED_KNEE=on` and `SHRAMKO_NATIVE_BLUE_KNEE=on`, blind, the scale in the goggles | identical values with the switches unset; with both on, all ten patches differ in red, blue, deep blue, violet, magenta, pink; yellow, green, cyan, skin, grey unchanged |
| #320 | an NVENC card that opens `-refs 1` (ours): the run log and the session command | the same `-refs 1` command as 1.7.0, no `-dpb_size`; the refusing card (GTX 16xx) is not here: ask in #300 for a run of the train build |
| #346 | pauses (health or idle) and late drops in the A/B runs: time from the end of a pause to the first key picture in the goggles; in the helper log a second `idr` right after a late key picture | no picture standing still for up to 1 s after a pause; not reproducible on demand (the author's whole-session test covers the path) |
| #313, #315, #343 | not stream-changing: #313 = the helper refuses options with `--synthetic`; #315 = tools and tests; #343 = a test | build check only (below) |

### Not verified

- 17 tests skip here for "needs the built sgl-capture-win.exe" (`test_native_synthetic.py` 15 incl. #313's 7 option
  cases, `test_native_helper_lines.py` 2): I may not build. Covered by: the lead's G7 build, then those two files run
  with the built helper (or CI's helper job, if it builds `windows-native`).
- The helper C++ of #310, #311, #313, #314 and the #314/#311 start-line merge is not compiled here (no build). Covered
  by: G7 build with `/W4 /WX`; the #314 merge resolution only joins two `snprintf` blocks, `shift[128]`, `keys[96]`.
- Every stream claim of the table above: not live-verified (G8 lines above).
- G4 and the GUI and Mac test files that stage_check names for the generic name `session`: see step 11; the full
  suite is the lead's G4.

### Requests to the lead

- R5 of the register: G4's 1800 s limit on the windows runner made #315's check red (log: `rc=124 1800.1s`). Raise
  the limit (`.github/` and `scripts/gates.py` are not this lane's files).
- stage_check names 197 test files for `session` (a generic def name in `eyepiece_pc.py`); per merge I ran the native
  and sender test files the diff touches, and stage_check `--run` once over the whole lane (step 11).

## Cost notes

- 13.12 lane worker: most turns went to waiting for stage_check `--run` (4 waits, 34 min): the generic def name
  `session` pulls 197-354 test files, near the whole suite. Cheaper: stage_check ignoring a stop-list of generic names
  (`session`, `run`, `main`), or the lead's G4 instead of `--run` for a lane of nine merges; reading nine diffs took
  9 turns and was needed.
- 13.12 reviewer: most turns went to waiting for stage_check `--run` (34 min, 4 polls); cheaper: stage_check
  passing `-rs` output or a junit file to a log itself (here PYTEST_ADDOPTS=--junitxml), and a worktree that already
  has `_upstream/goggles-bridge`, so the skips are itemized in the same run.
- 13.12 goggles-safety adversary: most turns went to tracing each rule across Python and the helper C++ (FreshQueue,
  KeyRequests, the screen rule, VBV and key sizes) and to looking for the receiver's `dropped` meaning (not in this
  repo); cheaper: a table in `docs/agent-map.md` of the helper's rules and which ones pan mode switches off, and the
  eyepiece receiver's EP_FRAME fields documented next to `ep_protocol.py`.
- 14.12 fix worker (pan FreshQueue): most turns went to waiting for stage_check `--run` (the generic `session` name
  again pulls most of the suite) for a one-line fix whose test and patch were ready; cheaper: for a fix stage that
  only applies a ready, verified patch, stage_check `--run` limited to the files the patch touches plus the
  reviewer's last full run, or the stop-list of generic names asked for above.
- 14.12 second-round adversary: 9 replies; the most went to confirming the pan wiring (session -> helper option -> C++ rule) across three files; cheaper: the fix report quoting the line numbers of `native_pan` and of the `pan_ppd` hand-off with the C++ lines.
