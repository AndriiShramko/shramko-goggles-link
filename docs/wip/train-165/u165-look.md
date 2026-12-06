# Lane u165-look: looking far down never jumps the view (Goggles 3, 360 player and DeoVR/YouTube head look)

Base: `origin/main` 21a22a7 (1.6.4 + #193 #196 #197 #198). Worktree `C:/dev/ggl-wt/u165-look`, branch `u165-look`.
Owner (06.12, verbatim in the vault brief): "это перескакивание на какой-то угол. Тут, наверное, нужно продумать, чтобы
такого не было у пользователей. Чтобы все комфортно они могли отсматривать." On 06.12 ~22:13 he wore Goggles 3, looked
far down and turned his head: "Да, перескакивал."

## Why (what failed before)
- 1.6.3 (= main now): the goggles' own Euler output flips at the pole (raw pitch about -90: yaw +-180, roll +-180);
  the view follows the flip -> about 150 deg jumps exactly at straight down (owner's log lp4: 2 jumps > 45 deg).
- `u164-flip` (reverted, code at 017135e, files `eyepiece-pc/vr360/view_math.py` PoleSafe etc.): an Euler branch state
  machine with hysteresis ("past the pole" branch, `face_off_yaw` 90 +- POLE_HYST, `POLE_MAX_ERR` release). On the
  owner's live head data it was WORSE: lp4 6 jumps of 145-180 deg at raw pitch -60..-84 with |roll| 66..115, run 2:
  7 vs 0. Reports: `C:/dev/ggl-wt/review-35/r5-lookdown.md`, `C:/dev/ggl-wt/review-35/flip-replay.md`. Do not rebuild
  that design.

## Goal and acceptance (tests decide)
1. On every fixture: 0 view steps > 20 deg between consecutive samples where the head's rotation (angle of the relative
   rotation between the two samples) is < 2 deg. Both outputs: the web360 page angles (`PoseMap.site` path, with and
   without prediction) and the vr360 player view.
2. Away from the poles nothing changes for people: where |raw pitch| < 60 deg the view differs from 1.6.3's by
   <= 0.5 deg (same fixtures), R / Shift+R recentre lines and behaviour as in 1.6.3.
3. Looking straight down and turning the head spins the picture continuously (no step), the way a head would see it.
4. NEG control: the acceptance test fails on 1.6.3 (lp4) and on 017135e (lp4, run 2).

## Method (lead's decision)
Build the head orientation as ONE rotation (quaternion or matrix) from the goggles' raw yaw/pitch/roll in their own
convention (find it from the code and confirm on the fixtures: both Euler forms around a flip must give the same
rotation within ~1 deg). Derive the page's yaw/pitch from that rotation with continuity by construction: forward vector
for pitch; yaw from the forward vector's horizontal part, blended near the pole with the head's up-vector heading so it
stays continuous through straight down (a smooth weight, not a switch). No branch state, no hysteresis, no "release at
once". Recentre (R) as a rotation applied before the conversion. The predictor (`web360/predict.py`,
`vr360/pose_predict.py`) works on the rotation or on the continuous output, never across a raw flip.

## Fixtures (copy trimmed, text only, keep each under ~400 KB)
- `C:/dev/ggl-wt/review-34/S1o-web360-pose.csv` (or `tests/data/u164_flip_s1o_lookdown.csv` at 017135e).
- `U:/Temp/goggles-video/train-164/r5-c4/lp4/web360-pose.csv`: GO 22:13:10, R at GO+20.1 s; keep GO+40..GO+100 s.
- `U:/Temp/goggles-video/train-164/r5-c4/lp/web360-pose.csv` (run 2): the look-down segments.
Replay harness to reuse: `U:/Temp/goggles-video/train-164/flip-replay/replay.py`, `table.py` (and r5-c4/tools/r5an.py).

## Stages (each its own agent, commit after every step, Status below)
- A (opus): fixtures into `tests/data/`, the convention check, the replay harness as a test helper, acceptance tests
  1, 2, 4 failing on main (NEG proof in Status). No product code.
- B (opus): the rotation-based conversion + predictor wiring; all acceptance tests pass; touched-module tests (vr360,
  web360) + ruff.
- C (opus): one independent review + adversary (pose path only; no device code is touched).
- Live: worn check with the owner (3 min, like R5) on a candidate of the next train; the laptop tester checks DeoVR/
  Simulator with R on the stand.

Files owned: `eyepiece-pc/vr360/view_math.py`, `eyepiece-pc/vr360/pose_predict.py`, `eyepiece-pc/vr360/player.py`
(pose entry only), `eyepiece-pc/web360/predict.py`, `eyepiece-pc/web360/session.py` (pose entry only),
`eyepiece-pc/web360/sites.py` (PoseMap only), new tests and `tests/data/u165_*`.
Rule: never start the launcher or the program; no goggles, no USB, no adb.

## Status
- [ ] A fixtures, convention check, harness, failing acceptance tests (NEG)
- [ ] B implementation, tests green
- [ ] C review + adversary
- [ ] live worn check

## Cost notes
