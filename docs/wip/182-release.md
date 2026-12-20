# Release 1.8.2 (train-182)

Worktree `C:/dev/ggl-wt/train-182`, branch `train-182`, start head 79687830. Facts only from `docs/wip/182-b006.md`,
`docs/wip/182-b006-laptop-l39-1.md`, `docs/wip/182-startstall.md`, `docs/wip/182-360stop.md` and
`git log 9cbd3ddc..HEAD`. No ffmpeg, ffprobe, Edge, app, launcher, adb or goggles (a live series runs on this PC).

## Steps

- [x] 1. `git fetch origin`: origin/main 9cbd3ddc is an ancestor of HEAD 79687830; nothing to merge.
- [x] 2. `__version__ = '1.8.2'`. Followed: README status line, Korean README status line (`docs/i18n/README.ko.md`,
  the 1.8.1 commit e0ebb376 changed it too). Left on purpose (history notes or fixtures, not the current version):
  `# 1.8.1 ...` comments in gui/analog.py, gui/analog_channel.py, gui/analog_runner.py, gui/stream.py,
  gui/ui/shell.html, orchestrator/deploy_goggles3.py, scripts/gates.py, shramko_goggles_link.py (lines 1698, 3176,
  3752, 3790), tests (docstrings, `tests/r181_recv_fake_api.js` fake `about` answer); README "in progress for 1.8.1"
  (Goggles → PC, Mac Analog panel: 1.8.2 does not change them); `## What 1.8.1 changes` sections; ICU/MPL numbers in
  packaging/licenses/PLATFORM-TOOLS-NOTICE.txt; other i18n READMEs name older versions (v1.3.2-v1.7.1), untouched.
- [x] 3. docs/STATUS.md (line 3 + `## What 1.8.2 changes` with Known open problems), README.md (status line +
  `## What 1.8.2 changes`), llms.txt (Version 1.8.2 line), AGENTS.md (current version + keyframe/NVENC/heat rule),
  new `docs/releases/1.8.2.md` (README and llms.txt link the notes of each version).
- [x] 4. `pytest -q tests -k "version or status or readme or llms or agents or release or docs or links or discord"`:
  310 passed, 5 skipped, 8800 deselected. The files that read `__version__` (test_launcher_131, test_start_notice,
  test_gui_update, test_gui_brand_links, test_selfcheck_env_lines, test_mac_package::test_core_version_is_the_launchers):
  107 passed. `scripts/gates.py --only LINKS`: PASS, 0 missing relative links. Not run: G2-G4, the full suite, ruff
  (no Python logic changed), anything with ffmpeg, Edge, the app or goggles.
- [x] 5. Commit `1.8.2: version and docs`, push to `train-182` (fast-forward only).

## Status

Release run (lead 39 decided 1.8.2 ships; candidate build-7adef91, SHA-256 e16d8746...2808fc2768, G1-G6 + LINKS,
CI both runners, G7 selfcheck PASS, inventory diff explained, all on 7adef917).

- [x] R1. Docs-only commit: `docs/wip/182-g8.md` (masked G8 summary: SHA, verdict table, 3b, 5c and R1 marked
  pre-existing); the three known problems with what to do in docs/STATUS.md, docs/releases/1.8.2.md, README.md and
  llms.txt; "live check pending" replaced with the G8 result. Pushed.
  Commit fb5a9b65.
- [x] R2. On fb5a9b65: `git diff --quiet 7adef917 HEAD` minus docs paths: equal. Gates G1, G5, G6, LINKS vs
  origin/main: 4 run, 0 failed (G6: 0 hard, 2 notice). `tests/test_start_notice.py`: 12 passed. CI:
  `gates (ubuntu-24.04)` and `gates (windows-2022)` completed success (Windows took about 50 min), no failure.
- [x] R3. PR #420 body rewritten, ready, merged `--merge --admin`: merge commit 09f0629f (parents 9cbd3ddc,
  fb5a9b65). `git diff --quiet 7adef917 origin/main` minus docs paths: equal.
- [x] R4. Annotated tag v1.8.2 on 09f0629f; `build_feed.py --check` "snapshot up to date" before the tag. Release
  https://github.com/AndriiShramko/shramko-goggles-link/releases/tag/v1.8.2 (notes + sweep, 0 assets, latest).
- [ ] R5. Site: set_release, 1.8.1 lacks, check, build, backup, deploy; live check; site commit.
- [ ] R6. Update feed (serial+1, latest 1.8.2, safety false) and community feed; read back from both addresses.

GitHub sweep since v1.8.1 (tag 9cbd3ddc, 2026-12-19): merged PR #417 (heat rule, our laptop tester lane L39-1);
no issue closed after the tag (#293 was closed by #401, which is in v1.8.1). Related, not closed: #77 (not smooth in
the goggles at ~100 fps). Open PRs #418, #419, #421, #422 (Mative21, n3) and the docs PRs are not in this release.

## Cost notes

- Most turns went to collecting the facts from four lane files (65 KB) and checking which `1.8.1` hits name the
  current release; a ready "release facts" block at the top of each lane file would have cut that to one read.
