# Release branch 1.10.4: our own work and 34 contributors' pull requests in one branch

Branch `release/1104`, worktree `C:/dev/ggl-wt/rc1104`. Local only: not pushed, not in main. Merges only, no rebase and no squash,
so the contributors' commits keep their SHAs and authors. No version bump yet. Nothing here was run on goggles.

## Order and state

- [x] start: `train/1104` 8b83e6d6 (our finished lanes, [1104-train.md](1104-train.md))
- [x] `intake/people-1231` 57541fac (34 pull requests, Hindi, the scanner of `lane/1104-scan-guard` 37a9bc7a)
- [x] Hindi: the texts that `train/1104` added
- [x] ci.yml: a pull request whose base branch is changed is checked again
- [x] `lane/1104-colour` 3564523d (B-142; Mative21's N3 `qsv-sys` commits are in it)
- [x] `lane/1104-review-fixes` 3b2f6263, and its new sentence in Hindi
- [ ] whole suite once on the joined head (the files both lanes touch come first), G3, Mac backend tests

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
  their new modules send no shell text to the goggles; every new module is in the spec, the second FFmpeg too.

## For the lead

- 12 pull requests of people who stand in `CONTRIBUTORS.md` already have no line for this change yet: #431 AnandPandey (the
  Hindi window), #460 kutsaltotem, #461 Mative21, #474 #476 #478 Canaill51, #496 #501 #505 #532 #533 #534 jonkers71. The same
  for Mative21's `qsv-sys` from `lane/1104-colour`.

## For the release notes

- N3, Start with a locked screen: the program now says why no encoder could take the screen, instead of starting blind. Up to 1.10.3
  it started with the first encoder that could encode a made-up picture, and no picture came (`orchestrator/n3_encode.py`
  `detect()`, from Mative21's commits). The reason of each encoder is in the run log; nothing is started on the goggles.
- Goggles 3 on NVIDIA with a 1920x1080 screen: right colours, from a second FFmpeg file. When Windows or a virus scanner does not let
  that file start, the published FFmpeg runs the same chain with the colours of 1.10.3, and the log says so. Not covered: a file
  that starts in the test and is refused later in the same session.

## Tests

Not run yet.

## Cost notes

(at the end)
