# u164-flip: no 180-degree jump of the view when looking far down (lead 34, 06.12)

Base `train-164` 7a8552b, branch `u164-flip`, worktree `C:/dev/ggl-wt/u164-flip`. Commit after every step, no push.

## Why
S1o on the owner's laptop (1.6.4 candidate 2, owner wearing Goggles 3, vault b98bec3): looking down to about -70 deg,
the logged pose's yaw and roll jump by ~180 deg (look-down phase: yaw 167 sd 91, roll 177 sd 76; missed poses 7 -> 51).
The owner felt it ("перескакивание на какой-то угол") and asked that users never get it. Everything else about the
head was fine to him (horizons in 360). Recorded data: `C:/dev/ggl-wt/review-34/S1o-web360-pose.csv` (100 Hz,
columns t_dev_us,t_pc_rx_us,t_pc_send_us,yaw,pitch,roll; 6324 rows; phases in the vault note: level, up +56, level,
DOWN -70.8, level, left/right) — the first rows are already at pitch -69 with roll ~99: look at them.

## Steps
1. **F1 where.** Find the chain goggles pose -> yaw/pitch/roll -> consumers: the goggles' pose source (the receiver's
   pose message, its quaternion or angles), the PC-side conversion, `web360` (DeoVR player injection `web360/sites.py`,
   the simulator page, R recentre from u164-pose), `vr360` (`view_math.py`, `gl_view.py`). Start at `docs/agent-map.md`.
   Decide from the CSV and the code whether the jump is an Euler-angle branch flip (y,p,r) == (y+180, -180-p, r+180)
   near the gimbal region, a wrong axis order, or something else. Write the finding in Status with line numbers.
2. **F2 fix at the source of the flip**, smallest change: e.g. carry the orientation as a quaternion/rotation to the
   point where each consumer needs angles, or pick the Euler branch continuous with the previous pose, or extract
   angles in the order the consumer uses so the singularity sits at +-90 of the consumer's pitch. Output for poses with
   |pitch| < 60 deg must stay as before within 0.01 deg (prove it on the CSV's level/up/left/right phases). R recentre
   keeps working (its tests).
3. **F3 tests.** A fixture cut from the CSV (the look-down phase plus a second of level before and after; keep it
   small, tests/data/) replayed through the fixed conversion: no sample-to-sample yaw or roll step > 20 deg while the
   head moves slowly, and the view direction (a unit vector from the angles) is continuous. NEG against 7a8552b. Then
   every test of the touched modules (`git grep -l` on them), ruff.
4. **F4 consumers.** If DeoVR's camera function or the simulator page get angles, check they render the same view for
   the fixed angles (a direction/rotation-matrix equivalence test, not a browser run).

Never run the program/launcher against goggles or USB; tests only. Python: `C:/dev/ggl-wt/venv313/Scripts/python.exe`.
Live check afterwards (not this lane): the laptop camera on DeoVR 360 while the goggles look down on the stand mount.

## Status
- [ ] F1
- [ ] F2
- [ ] F3
- [ ] F4

## Review (one agent, after F4): verdict first line SHIP/HOLD
## Cost notes
