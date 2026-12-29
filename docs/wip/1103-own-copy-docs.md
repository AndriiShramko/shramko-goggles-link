# Lane 1103-own-copy-docs

Two branches from `1e6237ac` (after the lead's reading): `lane/1103-own-copy-guide` with the guide, the known faults, the
build scripts and the prompt, and on top of it `lane/1103-own-copy-agents` with only the four files that steer agents and
their checks (CONTRIBUTING.md, "Changes to agent-steering files"). Merge order: PR 524, the guide, the agent files. A person with their own AI agent can repair the program on their own PC
with the documents of this repository; sending the repair back is a separate, later choice. Documents, two build scripts
and the prompt of the window. No goggles, no adb, no USB, no push.

## Status

- [x] `docs/your-own-copy.md`: what is needed (the one list), take and start, `__build__ = 'my'`, repair, checks, what may
  be changed, back, a new version, share
- [x] `docs/known-faults.md`: 15 rows; the test opens every named file, function, test and release note
- [x] The NDK is no step of a start any more: README, AGENT_SETUP and the five translated READMEs that had it
- [x] No folder of our own computer in documents and build scripts: `goggles-mods/build.sh` and
  `tools/goggles-recv/lvrelay/build.sh` ask for `NDKBIN`
- [x] The prompt of the window offers both ways (`gui/community.py`, English in every language, not in the i18n files)
- [x] `AGENTS.md` begins with the question; AGENT_SETUP, CLAUDE, llms.txt, CONTRIBUTING and agent-map lead to the guide
- [x] The guide's commands followed on a clean clone (below); what it showed is corrected in the guide

## Decisions

- **The list of what is needed stands in the guide**, not in a pip file: a copy is taken from the tag of the version the
  person has, and an older tag would not have the file. The test holds its versions equal to CI and `requirements-gui.txt`.
- **pyusb 1.2.1**, the version CI tests; AGENT_SETUP asked for 1.3.1 or newer, which no Windows check of ours uses.
- **The known faults are a page in `docs/`**, one link from AGENTS.md, the map, the guide and llms.txt.
- **Build scripts stop without `NDKBIN`** instead of trying one folder of ours. For the lead: set `NDKBIN` before
  `goggles-mods/build.sh` and `lvrelay/build.sh`; `UPSTREAM` is now `_upstream/natartos` of the checkout.
- **llms.txt said that the N3 "is not supported"**: changed to what STATUS.md says.

## Clean clone, 29.12.2026

A clone of this worktree, tag `v1.10.2`, its own `.venv` with Python 3.11.9, settings and logs sent to a folder of the test.

Worked: clone, `git switch -c`, the four packages (41 s, 64 MB), the version line in PowerShell, `duml.py`, ruff, the
checksums of `goggles-mods/dist` (7 of 7), `simulate_waiting.py` (17 scenes, 4 min 6 s), `fetch_upstreams.ps1` and the check
of goggles-bridge, 195 window tests, 58 receiver and encoder tests. A repair the way the guide says (the text for a missing
FFmpeg): the test red, the change, green, commit, nothing changed for the goggles; carried over to the head of this lane as
"the new version"; `1.10.2-my` printed.

Stuck, and changed in the guide:
- `git cherry-pick` refused, because the test file taken over from the old branch was in its way: the file goes first.
- The guide itself is not in the files of 1.10.2: read it from `origin/main`.
- `selftest.py` red once in 7 runs on clean code (nothing arrived at the fake receiver), 6 times 9 `PASS`. Cause not
  looked for.

The window: started hidden by a test script, with an empty USB list, adb and USB libraries refused and a lock name of its
own, because another project used goggles on this PC. It opened on 1.10.2 and on the changed copy and asked for neither adb
nor USB. The first try of that script printed nothing within 100 s; the two after it worked.

**Not run:** the plain `python shramko_goggles_link.py`, the official program and an own copy at the same time, everything
with goggles, `--selfcheck` (it reads USB), a PC without FFmpeg or adb, a download of FFmpeg or adb, a build with the NDK
(only the refusal without `NDKBIN`), the whole suite.

**Left:** `goggles-mods/dist-n3-video0/build.sh` still has our NDK folder as its default (N3 code, another lane); the
packaging spec and `find_adb` keep our folder as one of several places; comments in tests and `tools/` name our folders. The
text above the prompt in the window ("The maintainer reviews every change twice ...") still speaks only of sending a change:
it is in 15 i18n files. The three lines of the translated READMEs are in English. Discussion #55 on GitHub has older prompts.

## Cost notes

Most turns went to reading (AGENTS, README, release notes, the places in the code behind 15 faults) and to the clean clone.
Cheaper: a script with the exact old and new texts did 24 files in one step; `simulate_waiting.py` (4 minutes) belongs into
the background from the start.

