# Lane 1103-own-copy-docs

Branch `lane/1103-own-copy-docs` from `1e6237ac`. A person with their own AI agent can repair the program on their own PC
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
- [ ] The guide's commands followed on a clean clone

## Decisions

- **The list of what is needed stands in the guide**, not in a pip file: a copy is taken from the tag of the version the
  person has, and an older tag would not have the file. The test holds its versions equal to CI and `requirements-gui.txt`.
- **pyusb 1.2.1**, the version CI tests; AGENT_SETUP asked for 1.3.1 or newer, which no Windows check of ours uses.
- **The known faults are a page in `docs/`**, one link from AGENTS.md, the map, the guide and llms.txt.
- **Build scripts stop without `NDKBIN`** instead of trying one folder of ours. For the lead: set `NDKBIN` before
  `goggles-mods/build.sh` and `lvrelay/build.sh`; `UPSTREAM` is now `_upstream/natartos` of the checkout.
- **llms.txt said that the N3 "is not supported"**: changed to what STATUS.md says.

## Cost notes

