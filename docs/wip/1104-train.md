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
- [ ] #523 `lane/1103-remove-button` 6f87b3a7
- [ ] `train/1102` 5a2630ba (B-132, B-133, B-134, browser time limit)
- [ ] whole suite and gates against `origin/main`

## Conflicts and how they were solved

- #524, `shramko_goggles_link.py`: the version line. Kept 1.10.3 and the new `__build__` with its comment.
- #525: no conflict. The examples in `docs/your-own-copy.md` said v1.10.2 and v1.10.3 and would have been old at each
  release; nothing in the repository updates a number in a document. They say `X.Y.Z` (the person's version) and `NEW` now,
  with a test. "1.10.2 and older have no `__build__` line" is "1.10.3 and older": 1.10.3 went out without it.

## Tests

- After #524: update check, credits, community: 285 passed.

## Cost notes
