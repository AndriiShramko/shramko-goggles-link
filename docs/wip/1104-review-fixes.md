# Lane 1104-review-fixes: what the two reviews of the 1.10.4 train found

Base: `train/1104` 8b83e6d6. Branch `lane/1104-review-fixes`. No goggles, no adb, no USB.

- [x] 1. TG_STATE: the `t5e` line had no `;`, so the goggles' shell swallowed the SELinux line and every start and removal beside
  an installed Analog FPV ended with B3. Repaired; `tests/test_1104_tg_state_shell.py` runs the real text in a real shell on made
  goggles (`tests/goggles_shell.py`) in the reviewer's five states: every line, the decision, the gate of start and removal.
- [ ] 2. The same class in every other shell text.
- [ ] 3. Stop during the removal beside Analog FPV: the honest end text.
- [ ] 4. Both removal buttons act only on the pair the card names.
- [ ] 5. `00-common.md` section 1 names the two state files the removal deletes.
