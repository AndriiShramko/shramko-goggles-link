# Release branch 1.10.4: our own work and 34 contributors' pull requests in one branch

Branch `release/1104`, worktree `C:/dev/ggl-wt/rc1104`. Local only: not pushed, not in main. Merges only, no rebase and no squash,
so the contributors' commits keep their SHAs and authors. No version bump yet. Nothing here was run on goggles.

## Order and state

- [x] start: `train/1104` 8b83e6d6 (our finished lanes, [1104-train.md](1104-train.md))
- [x] `intake/people-1231` 57541fac (34 pull requests, Hindi, the scanner of `lane/1104-scan-guard` 37a9bc7a)
- [x] Hindi: the texts that `train/1104` added
- [ ] ci.yml: a pull request whose base branch is changed is checked again
- [ ] whole suite in parts, gates G1, G3, G6, LINKS, Mac backend tests, ruff
- [ ] later, on the lead's message: `lane/1104-review-fixes`, `lane/1104-colour`

## Conflicts and how they were solved

- `CONTRIBUTORS.md`: the ladder is written by `tools/community/build_feed.py`; both sides' people are in it, and
  `gui/ui/community/snapshot.json` is built anew (96 people).
- `docs/agent-map.md`: two rows next to each other, one from each side.
- `scripts/fetch_upstreams.ps1`: the list lives in `scripts/upstreams.txt` now (#478); it already had the pin of `train/1104`
  for OpenN3Display, a5dc3e0a.
- `tests/test_gui_u166_analog.py`: Hindi in the language list, the browser from `tests/page_browser.py`.
- `orchestrator/n3_screen.py`, `orchestrator/n3_transport.py`: no conflict, not opened.

## Clashes git did not see

- `tests/test_1104_goggles_versions.py` read the pin from `fetch_upstreams.ps1`, which holds none any more: it reads
  `scripts/upstreams.txt`. `THIRD_PARTY.md`, `docs/STATUS.md` and `gui/goggles_versions.py` name that file too.
- `gui/ui/i18n/hi.json` had 1010 of 1066 keys, and one text that `train/1104` had changed: 57 texts translated.

## Tests

Not run yet.

## Cost notes

(at the end)
