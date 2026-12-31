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
- [x] whole suite in parts, and gates G1, G3, G6, LINKS against `origin/main`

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
  `eyepiece-pc/eyepiece_pc.py` `FlowWatch.window()`, both lines kept: `stats['captured_fps']` (B-132) and `flow_line(dict(w, at=at))` (#519).
- `train/1102`, own commit after the merge: 036809dd changed the first words of the N3 readiness report (experimental, no
  longer "not supported") and one of the two tests that pin them. `tests/test_n3_report_adversary_r22.py` follows now.
- Checked with a script: every line that a branch, `train/1102` or main since their bases added stands in the train's
  file, except the version line, the two own changes above and the lines that a later branch rewrote.
- Not touched by anything here: `orchestrator/n3_screen.py`, `orchestrator/n3_transport.py`, `goggles-mods/dist`.

## Not in

- B-130 (the window stays on an early step while the N3 picture runs): it is not in `train/1102`, and no commit, branch or lane
  file here names it. `docs/invite-to-try`, the other thing in `train/1102`, is in main already.
- Mac app: it has neither the words of B-135 nor the "keep the goggles on" message of #519 (both lanes say so).
- Code comments of the 1103 lanes say "1.10.3" or "1.10.2" for what goes out with 1.10.4. Nothing a person reads does.

## Live check on goggles (nothing here ran on any)

1. **Goggles 3, ordinary Start**, 10 minutes, Stop, Start again: picture, delay and the new `picture flow 3 s: at N s` line.
   B-134 changed the encoder test for everybody, so look at which encoder was chosen: NVIDIA, Intel and, if there is one, AMD.
2. **Goggles 3, screen at 30 Hz** (stands for a weak PC, B-132): the step to an even 30 inside one connection, the notice on
   Home, no longer black gap than at the step 100 to 50, and back up.
3. **Goggles 3 with Analog FPV kept (tinkerglass 0.5.0)**: Start asks (hotspot and Screen Cast are named), the picture comes,
   after switching the goggles off and on ANALOG is back. While an install of Analog FPV runs, Start must refuse.
4. **Remove from the goggles** (Goggles screen, last card): afterwards no `/data/.natartos_status` and `.natartos_bootcount`, the
   next Start installs again. With natartos mods in the folder both files stay.
5. **Give the USB driver back to DJI**, without administrator rights: one Yes in Windows, DJI Assistant 2 sees the goggles, the
   next Start sets the driver up again.
6. **Integra or Goggles 2**: ordinary Start on NVIDIA; then a laptop with Intel graphics only: the log has two tries, look at the
   largest and the latest pictures, the encoder that ran and the CPU load.
7. **Analog package v0.8.0 or later**, Install and Remove on Goggles 3: the message to keep the goggles on, Stop held back, the
   question at X. Only for a package that prints the three lines.
8. **N3**: one Start, only to see that nothing changed there.
9. wtfosG3 needs goggles that have it: read the text only.

## Tests

Window tests ran with Chrome in the place of Edge, and every real adb was a missing file, by a runner outside the repository.

- After #524 285, after #525 246, after #526 198 passed. After #528, every test that names the bridge: 1372 passed, 101 skipped
  (goggles-bridge was not there; see the last line). After #529 and #512: 255, and 12 of the groups around them (2098) passed;
  that run was stopped for the whole suite. After #519 307, after #523 663, after `train/1102` 114 passed.
- Whole suite at f03239c7, 588 files, 4 processes: 10802 passed, 234 skipped, 9 failed:
  - 1 real: the N3 report's second test, solved in ecaa9763 (that file and its neighbour: 51 passed);
  - 6 in `test_play360_*`: the runner started itself again in a child process; repaired, all of them pass;
  - `test_vr360_decode.py::test_decoder_thread_follows_the_clock`: a test on real time on a busy PC, fails on main the same way
    (3 of 3 there); its code is not changed here;
  - `test_web360_notice.py`: Chrome did not come up in 40 s; alone it passes here and on main.
- With the pinned goggles-bridge (`SHRAMKO_GOGGLES_BRIDGE`), the 54 bridge files: 1514 passed, 2 skipped.
- `mac-app/backend/tests`: 184 passed, 6 skipped. `ruff check .`: passed.
- Gates against `origin/main`: G1, G3, G6 (0 hard, 4 notices), LINKS passed. G4 is the whole suite above; G2 and G5 were left out.
- Language files: 15 with the same 1053 keys, 44 new or changed English strings, each with a translation, same placeholders, no
  em dash. The translations are machine translations.
- Not run: anything on goggles, a real encoder test on a graphics card, the real window (WebView2), the Swift app.

## Cost notes

Most turns went to waiting: the whole suite took 35 minutes with 4 processes, 20 of them the shell tests of the watchdog in one
group; put `test_watchdog_sh.py` and `test_web360_*` into groups of their own and start them first. Main started Edge and could reach
the real adb from a test (before #512), so a runner that replaces both had to be written: keep one in the repository.
