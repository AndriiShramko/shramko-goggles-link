# Release 1.8.7 (train-187), part one: code pull requests

Worktree `C:/dev/ggl-wt/train-187`, branch `train-187` from origin/main e557756c. Each pull request is a merge commit of its
author's own commits, our fixes are separate commits on top. No goggles, USB, adb, installer build or GitHub writes in this
part. Security notes per pull request: `C:/dev/ggl-wt/logs-187/security-<PR>.md` (this PC). Log: `logs-187/train.txt`.
Later from their own workers: `lane/187-capture-rate`, `lane/190-foreign-mods`; their files' logic is not touched here.

## Status

- [x] 1. #432 (jonkers71, a8454dc4), merge aa8899c9: `LiveProtocol.abandon_unfinished()`. Nothing calls it yet. No change of ours.
- [x] 2. #437 (jonkers71, 8ac8569e), merge a30ebe20: goggles chosen by USB port. The head had moved since the review (second commit of
  23.12: the reason reaches the window and the Mac app); read in full. No change of ours. Its CI: Ubuntu ended in the download
  of ffmpeg (runner mirror), `swift` was cancelled.
- [x] 3. #438 (jonkers71, 130e7a2d), merge a975addf: Mac recorder. The head had moved too; the author had already fixed the two small
  points of the review. Its `swift` job failed on two timing tests (73 pictures, not over 100): a 35 ms sleep took about 77 ms on
  the runner. d4c905c2: the writer holds two appends for 3.5 s against a budget of 6 s, the two bound tests release the append after
  `feed` has returned, the cancel test has more room. **Not compiled or run: Swift needs a Mac.**
- [x] 4. #443 (andriishramko-fpv, 7db34d17), merge 1cf2921c: N3 host address (#441). The merge changes two files, both byte for byte the
  pull request's own. 49f3a223: a missing right is known by the error's class. The fix proposed in the review (HResult -2147024891)
  would not have worked: measured without rights, `New-NetIPAddress` gives HResult -2146233088, category PermissionDenied and
  NativeErrorCode AccessDenied. Also: the status query names its failure and is asked once more; another error is not blamed on rights.
- [x] 5. Issue #436, b06d8cf0 and 7f93d441: Mac `--uninstall` removes the files, no picture; unknown stream options are refused before adb
  and USB, as in the Linux launcher. NEG OK on e557756c (12 failed, 1 error).
- [x] 6. #371 (TN000, 3d8e3825), merge 78c7183b, and one commit of ours: "Colour position on the copy chain: checked once on the ffmpeg in
  use (#371)". The two are one set; how to take them out, and the live A/B, are in [187-colour-ab](187-colour-ab.md). The known limitation
  is in the draft [1.8.7](../releases/1.8.7.md). Cost on this PC, FFmpeg 9.1, 1920x1080: 0.2 to 0.9 ms more for each picture.
- [x] 7. CONTRIBUTORS.md: TN000 (#396 from #175, #371), jonkers71 (#432, #437, #438), carlosmontes0801-creator (the report #436); #175 out of
  the running items. Snapshot rebuilt, 78 people. Main (e557756c) fails three board tests; the lines of #445 that repair them are taken
  over as they are.
- [x] 8. Checks, 23.12: 201 related test files in three parts 4,912 passed, 116 skipped (Python 3.11, FFmpeg 9.1 on PATH; window text and
  board tests are among them); `mac-app/backend/tests` 185 passed, 5 skipped. Gates G1, G3, G5, G6, LINKS: 5 run, 0 failed. The full
  suite was not run, on purpose.

## Next, for the lead

- When #445 is in main: `git merge origin/main`, then `python -X utf8 tools/community/build_feed.py` for the snapshot.
- Then the two lanes, the full suite, the adversary.
- The pull request of the train starts `macos.yml` by itself (it touches `mac-app/**`): that is the first run of the Swift tests of step 3.
- `docs/releases/1.8.7.md` is a draft with this part only; `__version__` is still 1.8.6.

## Not verified

- #371 on Goggles 3: the live A/B, before release. The numbers are one person's reading on firmware 01.00.1400.
- #438, #437 (Swift part) and our test changes in `WriterTests.swift`: not compiled, not run.
- #437 with two real devices on one Mac; #436 on a Mac with goggles.
- #443 on an N3: whether the address comes within 8 s, and the prompt on a Windows in another language (tested with stand-ins for the
  network commands in the real PowerShell).
- `tests/test_mac_launcher_one_copy_sigterm.py` is skipped on Windows; the CI of the branch runs it on Ubuntu.

## es (15th locale) reconciliation

origin/main shipped Spanish as the 15th UI language, with all 940 keys already present but some wording predating the
lanes' latest English. Fixed here: the fixtures that hardcoded 14 or an es-less expected-text dict
(`tests/test_recv_adb_relay.py` `AFTER_EACH_POWER_ON` + `== 14`→`15`; `tests/test_gui_181_recv_live1812.py` `RULED_OUT`
and `CHECKING`; `tests/test_game_load_notice.py` `MAYBE`) each got an `es` entry derived from the es.json string, and the
stale Spanish wording below was reworded to the current English meaning. DJI's on-goggles setting names stay English in
straight quotes (`"OTG Wired Connection to Computer"`, `"Share Liveview to Mobile Device via Wi-Fi"`); the Start button is
referenced by its Spanish label `Iniciar`, as fr/it/ru reference theirs.

NEEDS NATIVE CHECK: the following es strings are machine translations that a native speaker should confirm:
`home.plug_the_dji_goggles_3_into`, `picture.part_kb_cut`, `shell.rx_admin_note`, `shell.rx_help_steps`,
`shell.rx_help_no_picture`, `shell.rx_msg_idle`, `shell.rx_msg_needs_setup`, `shell.rx_msg_tile_off`,
`shell.rx_consent_t`, `shell.rx_consent_share`, `shell.rx_consent_left`, `shell.rx_consent_ack`,
`shell.rx_msg_consent_needed`, `shell.building_vista`, `shell.building_n3_t`, `shell.building_n3`,
`shell.reconnect_body`, `shell.service_mode_body`, `py.goggles.n3_analog_downgrade`, `report.email_bad`
(`report.email_placeholder` is the literal `name@example.com`, not a translation).

## Cost notes

- Part one: reading the five diffs and the review took the most, about a third of the turns. Two heads had moved after the review, so
  their second commits had to be read again. Cheaper: the brief names the head it reviewed, and a new test file is checked for a skip on
  this system before its negative control (exit 5, "1 skipped", counts as NEG OK).
- Part two (the five merges): most turns went to the es.json fallout. origin/main shipped a 15th
  locale (Spanish) that the lanes (and ~17 tests) predate, so the full suite showed dozens of
  "14 languages" count and Spanish-content failures that masked the real picture. Cheaper next
  time: before merging main, grep the suite for the hardcoded locale count and whether a new main
  locale is key-complete, so the count vs value split is known up front and not discovered test by
  test. The code conflicts themselves (bridge/eyepiece auto-merged; n3_stream_mode = n3-whole;
  shell.html via sync_shell_i18n.py) were quick.
- Part three (es suite green): most turns went to dumping en-vs-es for every key the 43 tests touch and deriving which
  es strings were stale vs which in-test dicts hardcoded 14. Cheaper next time: one script that, for a new locale, diffs
  each tested key against en and flags value drift (translated literals like `name@example.com`, missing firmware counts,
  English DJI names that got localized) up front, so the reword list is known before running a single test.
