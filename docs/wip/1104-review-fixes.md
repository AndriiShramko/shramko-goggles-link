# Lane 1104-review-fixes: what the two reviews of the 1.10.4 train found

Base: `train/1104` 8b83e6d6. Branch `lane/1104-review-fixes`. No goggles, no adb, no USB.

- [x] 1. TG_STATE: the `t5e` line had no `;`, so the goggles' shell swallowed the SELinux line and every start and removal beside
  an installed Analog FPV ended with B3. Repaired; `tests/test_1104_tg_state_shell.py` runs the real text in a real shell on made
  goggles (`tests/goggles_shell.py`) in the reviewer's five states: every line, the decision, the gate of start and removal.
- [x] 2. The same class in every other shell text: none found. `tests/test_1104_goggles_shell_texts.py` takes the texts of 16
  modules out of the source; each goes through `sh -n` and a look for a command that a closed quote swallows (`sh -n` calls the lost
  `;` correct). The joined queries that only read run on the made goggles and their own parsers get every field: UI_AFTER, UI_STATE,
  WD_PROC, BRIDGE_PID_CMD, ENDED_CMD, WD_CGROUP_CMD, WD_LOG_READ, LOADER_LOOK, the wait for the loader, the SELinux read,
  HEALTH_CMD, LOOK, STATE_LOOK, the removal's read-back, the scan for other programs and the short look, share_switch READ. VENDOR_RW
  and `tg_stop_cmd` had such tests. `service_mode.py` and `device_profiles.py` send no shell text of their own.
  Only read by `sh -n`, not run: TMP_PROBE and TMP_MODE_READ (they make or remove a probe file), WD_STOP and every other text that
  changes something. Not opened: `orchestrator/n3_screen.py`, `orchestrator/n3_transport.py`, so what they send is not checked.
- [x] 3. Stop during the removal beside Analog FPV (`_uninstall_owner_tg`): the end is marked as doubtful, so the window and the
  console say to switch the goggles off and on; nothing is set back blindly. `tests/test_1104_removal_cut_short.py`.
- [x] 4. Both removal buttons act only on the pair the card names: the page passes its USB name, chosen or not, taken when the button
  is pressed; the window looks at USB first and starts nothing when that pair left; the copy with administrator rights gets the name
  of the pair that was found, and every read of `restore_usb()` is of that pair. One new sentence in 15 languages (machine
  translations): `py.texts.removal_gone`. `tests/test_1104_removal_pair.py`. Goggles without a USB name go as before.
- [x] 5. `00-common.md` section 1 names the two state files the removal deletes.

`tests/test_window_texts_170.py::test_the_forms_are_these_keys` was red on 8b83e6d6 already: its list lacked the two N3 sentences of
B-130. They are in it now, with the new one.

## Cost notes

Most turns went to waiting for the 221 test files that name these parts (19 minutes in two processes). One old fake of
`winpnp.list_goggles` took no arguments; its test failed and left SHRAMKO_GOGGLES set, which made 214 more tests of the same process
fail. Cheaper: run the tests that fake a changed function first, then the wide run.
