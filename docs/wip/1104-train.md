# Train 1.10.4: our own finished work in one branch

Branch `train/1104`, worktree `C:/dev/ggl-wt/t1104-train`, base `origin/main` e1202838 (1.10.3). Merges only, no rebase,
no squash. No version bump here. Not pushed. Nothing here was run on goggles.

## Order and state

- [x] #527 `lane/1103-credits` a6584df6
- [x] #524 `lane/1103-own-copy` 1e6237ac
- [x] #525 `lane/1103-own-copy-guide` a6bbb653
- [x] #526 `lane/1103-own-copy-agents` 968e91c1
- [x] #528 `lane/1103-intel-size` 13b93a4e (B-139)
- [x] #529 `lane/1103-wtfos-words` 2e97904b (B-135)
- [x] #512 `lane/1103-tg050-status` b9fd394c
- [x] #519 `lane/1103-window-log` 839e2df8
- [x] #523 `lane/1103-remove-button` 6f87b3a7
- [x] `train/1102` 5a2630ba (B-132, B-133, B-134, browser time limit)
- [ ] whole suite and gates against `origin/main`

## Conflicts and how they were solved

- #524, `shramko_goggles_link.py`: the version line. Kept 1.10.3 and the new `__build__` with its comment.
- #525: no conflict. The examples in `docs/your-own-copy.md` said v1.10.2 and v1.10.3 and would have been old at each
  release; nothing in the repository updates a number in a document. They say `X.Y.Z` (the person's version) and `NEW` now,
  with a test. "1.10.2 and older have no `__build__` line" is "1.10.3 and older": 1.10.3 went out without it.
- #526, #528: no conflict.
- #529, #512, #519, #523 and `train/1102`: the generated English line in `gui/ui/shell.html`: ours, then
  `scripts/sync_shell_i18n.py`. The rest of that file merged by itself.
- #529, own commit after the merge: `py.texts.wtfos_link_lost` has a 4th line in 15 languages (a user, 31.12: with only the
  Visor plugin off it went on, the other program's own uninstaller helped).
- `train/1102`: `docs/agent-map.md`, the row of foreign mods from #529 and the row of `receiver_files.py` from B-133;
  `eyepiece-pc/eyepiece_pc.py` `FlowWatch.window()`, both lines: `stats['captured_fps']` (B-132) and `flow_line(dict(w, at=at))` (#519).
- `train/1102` holds no change for B-130 (see "Not in").

## Not in

- B-130 (the window stays on an early step while the N3 picture runs): no commit on any branch names it.

## Tests

- After #524: update check, credits, community: 285 passed.

## Cost notes
