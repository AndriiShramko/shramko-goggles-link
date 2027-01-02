# Release branch 1.10.4: our own work and 34 pull requests in one branch

Branch `release/1104`, worktree `C:/dev/ggl-wt/rc1104`. Pushed, not in main. Merges only, no rebase and no squash,
so the contributors' commits keep their SHAs and authors. The version is 1.10.4. What ran on goggles: [Live checks](#live-checks).
27 of the 34 pull requests are from 16 other people, 7 from our own two accounts.

## Order and state

- [x] start: `train/1104` 8b83e6d6 (our finished lanes, [1104-train.md](1104-train.md))
- [x] `intake/people-1231` 57541fac (34 pull requests, Hindi, the scanner of `lane/1104-scan-guard` 37a9bc7a)
- [x] Hindi: the texts that `train/1104` added
- [x] ci.yml: a pull request whose base branch is changed is checked again
- [x] `lane/1104-colour` 3564523d (B-142; Mative21's N3 `qsv-sys` commits are in it)
- [x] `lane/1104-review-fixes` 3b2f6263, and its new sentence in Hindi
- [x] whole suite once on the joined head 06b52125, G3, Mac backend tests
- [x] e12465ee, from the review of the colour lane: a second FFmpeg that does not start does not cost the chain
- [x] the changed FFmpeg is no longer in the installer: the program makes the copy on the PC ([1104-colour.md](1104-colour.md))
- [x] version 1.10.4: `__version__`, README, `docs/STATUS.md`, `llms.txt`; code comments that named 1.10.3 or 1.10.2 for work that goes
  out now (`AGENTS.md` names no version)
- [x] `CONTRIBUTORS.md`: 13 new lines, `gui/ui/community/snapshot.json` built anew
- [x] release notes [1104-notes.md](1104-notes.md), the page `docs/releases/1.10.4.md`, the update feed's next file `1104-latest.json.txt`
- [x] installer built from d1a344c1, and run on our Goggles 3 ([Live checks](#live-checks))
- [x] documents only: the way to repair it with your own AI agent in the issue forms, README and FAQ; the first alpha of the AR gates;
  one sentence under "Checked on"
- [ ] the lead: `LIVE-INTEGRA` below; then pull request and release page

## Live checks

For the release page. The notes only link to it.

LIVE-G3: installer SHA-256 `7ab3696f060b1efaca27d3cf9df2b46a950da3a3283b61eac9b53603301ceb79`, 31.12.2026 to 02.01.2027, our Goggles 3,
a laptop, the Intel encoder.

- Start, ten minutes of picture at 97 pictures a second, Stop, Start again.
- The colours on Intel differ from the given ones by at most 2 of 255.
- "Remove from the goggles" leaves none of our files, and `/vendor` is read-only.
- Start after a removal installs the receiver again.
- Stop during a removal says truthfully that files may remain.
- Beside a temporary Analog FPV the program refuses and says what to do.
- Not run: NVIDIA colours in the goggles; a restart right after a removal; the question beside a permanently installed Analog FPV;
  the start check with leftovers of an earlier run.

LIVE-INTEGRA:

## Conflicts and how they were solved

- `CONTRIBUTORS.md`: the ladder is written by `tools/community/build_feed.py`; both sides' people are in it, and
  `gui/ui/community/snapshot.json` is built anew (96 people).
- `docs/agent-map.md`: two rows next to each other, one from each side.
- `scripts/fetch_upstreams.ps1`: the list lives in `scripts/upstreams.txt` now (#478); it already had the pin of `train/1104`
  for OpenN3Display, a5dc3e0a.
- `tests/test_gui_u166_analog.py`: Hindi in the language list, the browser from `tests/page_browser.py`.
- `lane/1104-colour`, `lane/1104-review-fixes`: no conflicts.
- `orchestrator/n3_screen.py`, `orchestrator/n3_transport.py`: no conflict, not opened. The first one changes with
  `lane/1104-colour` and is exactly that lane's file.

## Clashes git did not see

- `tests/test_1104_goggles_versions.py` read the pin from `fetch_upstreams.ps1`, which holds none any more: it reads
  `scripts/upstreams.txt`. `THIRD_PARTY.md`, `docs/STATUS.md` and `gui/goggles_versions.py` name that file too.
- `gui/ui/i18n/hi.json` had 1010 of 1066 keys, and one text that `train/1104` had changed: 57 texts translated,
  and one more after `lane/1104-review-fixes`.
- Two tests counted the languages: `test_1103_stay_on.py` (15, now 16) and `test_b135_wtfos_link_lost.py` (30 texts, now 32).
- ci.yml: with `edited` a changed title would have cancelled the running check of the same pull request: it has a concurrency
  group of its own.
- Checked, nothing to do: `--region` (#474) stays on Intel's second try (B-139); no page test of the contributors starts a browser;
  their new modules send no shell text to the goggles; every new module is in the spec.

## For the lead

- `docs/releases/1.10.4.md` is the text of `1104-notes.md` under a title. A change in one of them goes into the other too. Under
  "Checked on" both link to the release page: on that page itself put the [Live checks](#live-checks) in the place of that sentence.
- `1104-latest.json.txt` is the next `latest.json` of the branch `update-feed` (serial 35). It passed `tools/update_feed_check.py` against
  serial 34. Set its date to the day of the release. The window has no other "what is new" text, and it shows these lines in
  English as they are: the feed has no languages.
- Canaill51 is Core on the code ladder now, by the ladder's own rule (12 contributions to the code).
- `andriishramko-fpv` (6 of the 34) has no line in `CONTRIBUTORS.md`: it is our own second account.
- The notes say "a second or two longer" for the first start of the picture: 1.5 s in a small packed test program on this PC.
  Compare with the built installer.

## For the release notes

- N3, Start with a locked screen: the program now says why no encoder could take the screen, instead of starting blind. Up to 1.10.3
  it started with the first encoder that could encode a made-up picture, and no picture came (`orchestrator/n3_encode.py`
  `detect()`, from Mative21's commits). The reason of each encoder is in the run log. The chain asks for
  the encoder after it has turned developer access on: run on the made goggles of `test_n3_screen_twin.py`, no receiver is copied and
  the goggles' own screen is not stopped, but "Nothing was changed on the goggles" in the message is not quite exact.
- Goggles 3 on NVIDIA with a 1920x1080 screen: right colours, from a copy of FFmpeg that the program makes on the PC. When there is
  no room, or Windows or a virus scanner does not allow the copy, also later in the session, the published FFmpeg runs the same
  chain with the colours of 1.10.3, and the log says why.

## Tests

Chrome only, no real adb, 2 processes, goggles-bridge at its pinned commit. Logs: `rc-*.log`.

- **The run to judge by: whole suite at 06b52125** (both lanes in): 614 files, 11335 passed, 144 skipped, 3 failed:
  - `test_vr360_decode.py::test_decoder_thread_follows_the_clock`: real time; alone it fails 3 of 3 here and 3 of 3 on main;
  - `test_native_sender_win.py::test_session_asks_for_one_key_picture_when_a_pause_ends_...` and
    `test_shown_guard_adversary.py::test_G2_one_shown_frame_...`: timing; green in the first run, alone 5 of 5 here and on main.
    Neither test file nor `native_sender.py` changed since main. Not seen red on main.
- After it only e12465ee changed code: the 85 files of the sender's start and the FFmpeg command lines: 1870 passed, 37 skipped, 0 failed.
  Its two new tests fail without the change.
- At 2b20116f: Mac backend tests 186 passed, 6 skipped; G1, G3, G6 (0 hard, 7 notices), LINKS passed; ruff passed.
- An earlier whole run at cddb7fec, before the two lanes: 608 files, 11230 passed, 143 skipped, 6 failed: the same `test_vr360_decode`; three on
  timing, alone 3 of 3 green (`test_186_queue_freeze`, `test_bridge_b082_capture_restart`, `test_native_helper_lines`); `test_b135` (the
  merge: 15 languages, repaired); `test_window_texts_170` (ours: `train/1104` had not listed two N3 texts, repaired by
  `lane/1104-review-fixes`). `test_1103_stay_on` (the merge, 15 languages) was found and repaired while it ran.
- At the version commit 55e5d008: the 59 test files that name the version, the contributors, the board, the texts, the feed or a changed
  comment: 1663 passed, 44 skipped, 0 failed. G1, G3, G6 (0 hard), LINKS passed; ruff passed.
- The path rule of reports (`feedback._HOME_RE`, `tests/test_1104_report_paths.py`): 88 of its 150 tests fail on 9ed5061d, all pass now;
  70 files on feedback, reports and privacy: 2035 passed, 17 skipped, 0 failed; G1, G6 (0 hard), LINKS, ruff passed. Over the 357074
  text lines of the repository old and new rule differ in 30, each a path with the folder after Users. Still without the rule:
  `--selfcheck` in the console (it prints the paths of FFmpeg and adb) and "Copy log" in the Mac app (`MainView.swift`). A path with
  doubled backslashes keeps the folders below the person's own readable, as before; one with single ones shortens them.
- After the copy of FFmpeg moved from the installer to the PC (362ad641): 152 affected files, 3510 passed, 40 skipped, 0 failed; G1, G3,
  G6 (0 hard), LINKS, ruff passed; the no-copy chain ran on a real NVIDIA card against the tests' receiver.
- At the documents commit after d1a344c1: 18 test files that read these documents: 449 tests, 1 red first (`test_one_button_guard`:
  the words "by hand" in README and FAQ, reworded, green after it).
- Not run in these tests: goggles, a real encoder on other graphics cards, the installer build, the Swift app, the
  WebView2 window, the workflow change on GitHub. The Hindi texts are a machine translation that no speaker has read.

## Cost notes

Most turns went to waiting for two whole runs (42 and 40 minutes) and to following lanes that came in while they ran: one whole run after the
last merge would have been enough. A language count written as a number cost a failure in two tests: count the files.
Release texts: most turns went to proving sentences of the notes. The lane files say what changed and which test shows it, so they were
the fastest source; two sentences of the lane files were not exact and needed the code or a run.
The copy of FFmpeg made on the PC: most turns went to the texts (some 20 files named the second file) and to waiting for the negative
control. One place for the text that the others link to would have been cheaper.
The path rule of reports: comparing the old and the new rule over every text line of the repository took one run and answered "does it hide
more than before" better than a list of examples.
The documents commit: most time went to one test run of 4.5 minutes that was red on two words. Run `tests/test_one_button_guard.py` alone first
after any change in README or FAQ: it takes seconds.
