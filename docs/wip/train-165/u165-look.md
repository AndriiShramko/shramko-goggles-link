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
- [x] A fixtures, convention check, harness, failing acceptance tests (NEG) (07.12, details below)
- [x] B implementation, tests green (worker 1: design; worker 2: vr360 predictor fix, lead's acceptance-2 rule,
  module tests, NEG; 07.12, see Stage B worker 2)
- [x] C review + adversary (07.12): HOLD, `C:/dev/ggl-wt/review-35/review-u165-look.md`; adversary
  `tests/test_u165_look_adv.py` on branch u165-look-adv (8 of 9 fail on e5287dd). B1: web360 jump circle at |pitch|
  61.7 roll 180 (28.3 deg past the pole), owner's heads reach 26.3 / 27.0 past; run2 worn 2 deg lower: 5 jumps max
  70.8 (1.6.3: 0). Fix direction (prototype green 37/37): blend start 60 -> 30 as c goes -0.5 -> -1.
- [x] B3 (07.12, lead 35 after HOLD): steps 1, 2, adversary 9/9, M1 test, m1-m4; see "Stage B3" below. Module run:
  see there.
- [x] B4a live conventions (07.12, tool commits a1a2b20 01c80b9, results in this commit): DeoVR direct = Ry Rx Rz(-roll)
  = the head (residual 0.000 over 192, pair 0.00); YouTube = Ry Rx Rz(+roll): roll mirrored (lp4 as YouTube 142 deg
  steps). Fix: YouTube sends -roll. See "Stage B4a".
- [x] B4b step 1 (07.12): YouTube sends -roll (`sites.PAGE_ROLL_SIGN`, applied in `Adapter.set`); harness drives the
  real adapters on a fake wire and builds each page by its measured camera (DeoVR Rz(-r), YouTube Rz(+r)); fixture page
  `ypr` = Rz(-roll), its YouTube calls ypr(-roll). Lane tests 70 of 70; NEG b535bff (sites.py) and 02d7928 (6 files):
  NEG OK, 15 YouTube tests fail on each. ruff clean.
- [x] B4b step 2 (07.12): 1.6.3 DeoVR direct into the measured camera: lp4 0 steps > 20 deg in all variants; the
  owner's two flips (GO+48.2, +73.6) snap the picture 18.1 deg in one sample (predictor at R5's 60 ms; R pitch zero
  alone 12.3; both off 0.76). Cause of "перескакивал" on DeoVR: NOT a > 20 deg jump in this model; see "Stage B4b".
- [x] B4b step 3: module run on e71311a's product code (`tests/test_vr360_*.py` + `tests/test_web360_*.py` without
  selftest, venv313, 787 s, log `U:/Temp/goggles-video/train-165/b4/b4b-module.log`): 431 passed, 14 skipped, 0 failed;
  `test_web360_sites.py -k "yt or youtube"` 10 passed (YouTube read-back -3.0 ran in Chrome), 1 skipped (live opt-in).
  Open: m2 (rotation-page predictor near a pole: lp4 16.1 deg at 60 ms), second review read, worn check.
- [x] B5 step 1 (07.12, lead 36 M1): prediction fades out near the poles (`view_math.predict_fade`, forward vector
  elevation, full below 60, none above 70, smoothstep), web360 `predict.faded` and vr360 `_view_pose`; rev2 test
  6 of 6, lane 76 of 76, NEG `--ref 81db12f` (4 files): NEG OK, lp4 deovr / youtube fail. See "Stage B5".
- [x] B5 step 2 (07.12): m3 acceptance 1 + 2 also at 60 ms (`rp.LIVE_PATHS` 'X@60', 1.6.3 reference
  `tests/data/u165_ref163_60.csv` from git archive 02d7928, which reproduces u165_ref163.csv bit for bit; truth a
  horizon later); m4 `rp.SITE_TO_HEAD` literal; m5 player NaN guard (in step 1's player.py); m2 pinned. New
  `tests/test_u165_look_b5.py` 6; lane 106 of 106. NEG OK: m4 joint sign change vs 81db12f u165_replay.py; m5 vs
  81db12f player.py; m2 vs 02d7928 (6 product files).
- [x] B5 step 3 (07.12): module run on 3a47d25's product code (`tests/test_vr360_*.py` + `tests/test_web360_*.py`
  without `test_web360_selftest.py`, venv313, 778 s, log `U:/Temp/goggles-video/train-165/b5/b5-module2.log`): 431
  passed, 14 skipped, 0 failed (the first run, `b5-module.log`, failed 1: simpose's stub of `Predict.pose` vs the 6th
  argument; fixed by the blend in 8709718). ruff clean on the 7 touched files. Numbers: "Stage B5". Open: third review
  read, live worn check.
- [x] B5 review-2 minor (07.12, test only): `tests/test_u165_look_player_fade.py::test_player_fades_the_prediction_near_the_poles`
  [up, down] drives the real `Player360._take_pose` / `_view_pose` (50 ms vs 0 ms player, pitch 100 deg/s, yaw 40
  deg/s): lead > 3 deg at |pitch| 10-50, < 0.01 at >= 70, falling through 60-70. NEG OK vs a temp commit 8eebb0f
  (player.py without `* self._fade`: lead 5.38 deg at 70-84). Lane 108 of 108, ruff clean. Product code unchanged.
- [x] B6 step 1 (07.12, opus, brief `C:/dev/ggl-wt/review-36/brief-u165-b6-quest.md`; L36-4 FAIL, Quest behaviour):
  no pitch zero anywhere (`sites.PoseMap`, `vr360.view_math.Recenter`); the front (yaw zero) by itself at every
  `_engage` (continuous head yaw; provisional at |pitch| >= 60, taken again under 60); R / Shift+R / the simulator's R /
  the player's R: front only, `session.FRONT_LINE`. L36-4 replay fixture `tests/data/u165_l364.csv`, new
  `tests/test_u165_look_b6.py` 17; touched files 179 of 179; NEG OK vs b66eff5 (4 product files): 7 of 7 nadir cases
  fail (17 jumps). Old tests changed: see "Stage B6". Worn pitch: see there.
- [x] B6 step 2 (07.12): module run on dde1de7's product code (`tests/test_vr360_*.py` + `tests/test_web360_*.py`
  without `test_web360_selftest.py`, venv313, 784 s, log `U:/Temp/goggles-video/train-165/b6/b6-module.log`): 431
  passed, 14 skipped, 0 failed. Then a docstring-only edit of `vr360/player.py` (its keys line: R turn only, never
  needed). Open: the lead's review, live worn check (no R in the script; a held straight-ahead phase for the offset).
- [x] B7 step 1 (07.12, opus, brief `C:/dev/ggl-wt/review-36/brief-u165-b7-front.md`, review 3
  `C:/dev/ggl-wt/review-36/review3-b6-yt60.md`): M1 `_engage` computes `again` (same page after a mid-roll ad) first
  and then takes no front; m1 `session.FRONT_POSE_AGE_S` 0.5: a pose older than that (`_pose_meta` pt) leaves the
  front due, at engage and in `_send`; m6 `FRONT_PITCH_MAX` only in `vr360.view_math`, `web360.sites` imports it via
  `predict`. New `tests/test_u165_look_b7.py` 5 (+ B6 17: 22 passed); NEG `--ref c17ec41` (session, sites, predict):
  NEG OK, 4 of 5 fail (mid-roll, stale, fresh's constant, m6; pre-roll passes on both, as it should). ruff clean.
- [x] B7 step 2 (07.12): m2 desk vs worn, `docs/wip/train-165/u165b7_still.py` (output
  `U:/Temp/goggles-video/train-165/b7/still-1.5.txt`): 1.5 s windows, spread = largest rotation from the window's
  first pose. Desk (run1 stand, 5638 windows) max 4.249, p99 0.750, p95 0.032, p50 0.012 deg; worn (run2 after GO +
  4 fixtures, 2877 windows) min 0.434, p1 0.879, p5 3.946 deg. Ratio worn min / desk max 0.10 (axis ranges: 0.585 /
  4.474). NOT clear (needs >= 3): item 4 NOT implemented; texts say R is optional for a front not where you want it.
  See "Stage B7".
- [x] B7 step 3a (07.12): module run on 59785cf (`tests/test_vr360_*.py` + `tests/test_web360_*.py` without selftest,
  venv313, 819 s, log `U:/Temp/goggles-video/train-165/b7/b7-module.log`): 427 passed, 13 skipped, 0 failed. 440
  collected (B6's log: ~445); `--collect-only` with c17ec41's 4 product files swapped in also gives 440, so the 5 are
  not this change (cause not chased). L36-4 replay `u165b6_l364.py --cut 20 85` (log `b7/l364-replay.log`): web360
  deovr predict@60 0 jumps, level |page pitch - head pitch| median 1.3 max 11.3 (= B6). Texts in the product: player.py
  keys docstring and session docstring say R is optional (goggles not on the head as the film started); `KEYS_LINE`
  already says "optional", unchanged. Pushed u165-look 59785cf.
- [x] B7 step 3b (07.12): u165-texts merge bcd577b (after its gates run on 238ec44 ended: `gates: 7 run, 1 failed
  (G5)`, G4 4185 passed 57 skipped; G5 = ruff F401 unused `threading` in `docs/wip/train-166/yt60_probe.py`, the yt60
  lane's file, not fixed here). One conflict in `session._engage` (u166's `deovr_time.track_on` + B7's `_ad_url =
  None`: both kept). README:92, STATUS:16, releases/1.6.5.md:20-25: "nothing needs pressing" removed; "R is optional:
  press it if the film's front is not where you want it, for example when the goggles were not on your head as the
  film started." FAQ has no such sentence. Doc-reading tests (9 files) + test_start_notice + B6 + B7: 143 passed;
  test_web360_simpose + test_u166*: 39 passed; ruff clean on touched files.
- [ ] live worn check

### Stage A result
- Fixtures (`tests/data/`, text): `u165_lp4.csv` 246808 B (5994 poses, GO+40..+100 s; R pose in the header: yaw
  -1.1807 pitch -6.0508 roll -10.8087, taken at GO+20.1 s), `u165_run2.csv` 117751 B (2853 poses, 3 segments with
  |pitch| > 60 padded 1.5 s), `u165_s1o.csv` 65844 B (1578 poses, 3 segments). `u165_ref163.csv` 77058 B: 1.6.3's
  views (4 paths) at every 4th pose with |raw pitch| < 60, 908 poses, written once on 56ac368 (never regenerate).
- CONVENTION (stage B builds on it): the goggles' raw angles are intrinsic Tait-Bryan yaw -> pitch -> roll,
  R = Ry(yaw) * Rx(pitch) * Rz(roll) exactly as `vr360/view_math.rotation_matrix` (camera -> world; x right, y up,
  z forward; +yaw head right, +pitch head up, +roll right shoulder down); pitch = elevation of the forward vector,
  always in [-90, 90]. At pitch -90 only yaw + roll is defined: the raw "flip" keeps yaw + roll (lp4: -33.49 -> -33.54
  and -31.45 -> -31.52) while yaw and roll each turn by 151 / 109 deg. Proof on the fixtures: at lp4's 2 raw flips
  (pitch -89.7 / -89.8) the head step in this convention is 0.60 / 0.29 deg, no larger than its neighbours'; read with
  roll mirrored or roll applied first the same pairs are 58.0 / 142.2 deg apart. Every pose with |pitch| > 75 (gap
  < 50 ms): max step 0.60 (lp4, 1758 poses), 1.28 (run2, 1332), 1.32 (s1o, 126); roll mirrored 142.2 / 27.1 / 176.8.
  Full-log scan of 48 orders x signs (34603 + 11804 + 6324 poses): only this convention and its equivalents (an even
  number of sign flips, the transposed order) keep the flip step at 0.60. run2 and S1o have no raw flip; their jumps
  (1.6.3 S1o +41.14 s 88 deg; 017135e run2 7x) are fast yaw/roll swings of opposite sign at the degenerate pole.
- Harness `tests/u165_replay.py` (from flip-replay/replay.py): the real `Web360Session._send` + `_key('recentre')`
  (start: `pose_map.recentre(first yaw)` as the pump does at engage), the real `Player360` constructor (info given:
  no probe, no GL) + `_take_pose` / `_view_pose` / `recenter()`. Head step = rotation angle in the convention (own
  copy); page step = max(|d yaw| wrapped, |d pitch|, |d roll| wrapped), roll included because YouTube's direct hook and
  the simulator take roll; player step = rotation angle of `view_math.rotation_matrix(view pose)`.
- Tests `tests/test_u165_look.py` (28): acceptance 1 `test_no_view_jump_while_the_head_is_slow` (3 fixtures x web360
  predict auto / raw, vr360 predict 50 ms / raw), acceptance 2 `test_away_from_the_poles_the_view_is_163s` (same 12,
  against `u165_ref163.csv`, 0.5 deg) + `test_recentre_keys_and_lines_as_in_163`, acceptance 4 permanent control
  `test_the_check_catches_163_on_lp4` (frozen 1.6.3 page formula: the 2 jumps at GO+48.2 / 73.6 s are found), the
  convention test, fixture sanity. ruff clean.
- NEG on main (stage A changes no product file, so the worktree run IS main; `neg_control.py --ref 56ac368` refuses:
  "every named file equals its version"): 5 failed, 23 passed. Acceptance 1 fails lp4 web360 predict (4 jumps, max
  151), lp4 web360 raw (3), lp4 vr360 predict (3: 32 / 31 at the flips and 23 at +6.58 s, raw roll crossing +-180 at
  pitch -85: the vr360 predictor does not unwrap roll), s1o web360 predict and raw (3 each, max 88); passes lp4 vr360
  raw, run2 x4, s1o vr360 x2. Stage B proves its own NEG with `neg_control.py --ref 56ac368 --files <B's files> -- <pytest ... -k lp4>`.
- NEG on 017135e (the 5 pose files by `git show` into a temp tree with the same tests, not a checkout): 10 failed, 18
  passed. Acceptance 1 fails lp4 web360 predict / raw (6 jumps each, max 180), lp4 vr360 predict / raw (1 each: 50 /
  36 deg at raw pitch -60), run2 web360 predict / raw (7 each); acceptance 2 fails lp4 x4 (pose 3636 at raw pitch
  -34: 180 deg from 1.6.3: the u164 branch stayed "past the pole").
- For B: keep page roll continuous too (it is in the page step); fix the vr360 predictor's roll wrap (a non-pole jump);
  the lp4 R zero is pitch -6.05, so acceptance 2 checks that R's pitch zero away from the poles still matches 1.6.3's
  `pitch - pitch0` within 0.5 deg (a world-frame recentre rotation may not: not measured).

### Stage B (worker 1, 07.12, NOT finished: 23 of 28 green; the 5 red are acceptance 2 on the predict paths)
Design in the product files (uncommitted parts: none):
- `vr360/view_math.py`: `head_pose(yaw, pitch, roll)` -> (continuous yaw, pitch, roll), residual. |pitch| <= 60
  (`POLE_FROM`): the goggles' numbers unchanged, residual None (so 1.6.3 exactly). Beyond: H = rotation_matrix(raw);
  pitch = forward elevation; yaw = heading of `(1-w)*forward_h + w*s*up_h` (s = -forward.y: top of the head when
  looking down, back of it looking up); roll = the z-rotation of `(Ry(yaw)Rx(pitch))^T H`; residual E with
  rotation_matrix(angles)*E == H. Weight `pole_weight(pitch, c)`: smoothstep from 60 to an end that is 90 when the
  forward and up headings agree (c = +1, upright) and `POLE_TO_PAST` 64 when they are opposite (c = -1, head bent
  PAST straight down: goggles' roll near 180), end = 90 - 26*((1-c)/2)^2. Why: past the pole the yaw MUST turn 180 deg
  between the pole (up heading) and pitch 60 (goggles' yaw, acceptance 2); a gentle 60..90 weight put that turn's
  singular point at pitch ~70 roll 180, where run2 (+10.14 s, pitch -70 roll -171) and S1o (+40.76 s, -70 / 178)
  are: 8 and 3 jumps of 24..51 deg. With the end at 64 the turn sits at |pitch| ~61.6, roll 180 (no fixture pose, but
  review 35 m4: the owner's nearest poses were 3.9 / 4.3 deg from it, lp4 / run2; moved to raw 48.1 by B3, below).
  Topology: no continuous yaw exists on all rotations; with acceptance 2 the singular point is forced into the band
  pitch 60..90 on the past-the-pole side; this places it at its edge. `rotation_angles(rot)`: exact inverse of
  rotation_matrix (pole included). `Recenter.apply(..., residual, zero_shift)`: view = 1.6.3's numbers on the
  continuous pose; with a residual: rotation_angles(rotation_matrix(view) * E) = the recentred head exactly (the pitch
  zero is a tilt about the horizontal axis square to the continuous heading: identical to 1.6.3's `pitch - pitch0`
  away from the poles). zero_shift: the yaw zero is taken in the GOGGLES' yaw as 1.6.3 (S1o starts at pitch -69 roll
  99: a zero from the continuous yaw put the whole S1o vr360 run 39 deg off 1.6.3).
- `vr360/pose_predict.py`: roll unwrapped like yaw. `vr360/player.py` `_take_pose`: head_pose, push the continuous
  angles, keep residual and zero_shift; `_view_pose` passes them to Recenter.
- web360: `sites.PoseMap.head` (= view_math.head_angles, re-exported by predict.py); `session._send`: `_head` stays
  the goggles' numbers (R zeros as 1.6.3: yaw and pitch from the raw pose), then PoseMap.head, then predict, then
  `site`. Engage zero unchanged (raw yaw).
Measured (`docs/wip/train-165/u165b_scan.py 90,64,2`, all 12 paths; head step < 2 deg): jumps 0 everywhere; max view step lp4 web 8 deg, run2
web 2, S1o web 4, every vr360 path <= 2. Acceptance 2: raw paths 0.00 / 0.01 deg. RED: predict paths right after a
pole exit (10..160 ms after |pitch| was >= 60): lp4 web predict 0.59 (pose 5112, pitch 59.0 roll 116), run2 web predict
0.61 (pose 2100), vr360 predict lp4 1.21, run2 1.44, S1o 1.46. Checked against the head 50 ms later (the prediction's
target): web the same error as 1.6.3 (1.90 / 2.59 both); vr360 the new one is NOT nearer (lp4 0/5 nearer, 1.6.3 mean
0.38 vs new 0.78; run2 1/5; S1o 2/2 nearer). So it is not only 1.6.3's pole garbage: the vr360 predictor's low-pass
rate memory (SMOOTH 0.2) keeps the continuous yaw's blend drift (w changing, not a head turn) after the exit.
Left for the next worker:
1. vr360 predict at pole exits: try (a) predicting the head as a rotation delta in the head frame H * A^T * A_pred
   instead of A_pred * A^T * H, (b) feeding the predictor the goggles' raw numbers while |pitch| <= 60 for all poses
   in its history and the continuous ones otherwise is NOT allowed (raw flips), (c) a gentler upright end (the scan:
   gentle 60..90 gave lp4 vr predict 0.71, run2 1.44, S1o 1.44: the run2/S1o part is in every config). Measure with
   `docs/wip/train-165/u165b_truth.py` (error to the head 50 ms later), not only against 1.6.3.
2. web predict 0.59 / 0.61 are identical in every weight config incl. a gentle one and equal 1.6.3's error to the
   truth: likely the roll unwrap or HeadAhead history across the 60 line; find the cause before asking the lead to
   accept them.
3. Then: tests/test_vr360_*.py, tests/test_web360_*.py (not the slow browser selftests), ruff (clean now on the 6
   files), NEG `neg_control.py --ref 02d7928 --files <the 6 files> -- pytest tests/test_u165_look.py -k lp4`.
Not verified: touched-module tests, NEG (not run yet).

### Stage B (worker 2, 07.12): finishing by the lead 35 decision
- [x] 1. vr360 predictor fix. `player.py`: two `PosePredictor`s, `_predictor` fed the continuous angles (head_pose),
  `_predictor_raw` fed the goggles' own numbers; `_view_pose` predicts with the raw one while the last pose is in
  the pass-through zone (residual None, |pitch| <= 60: there continuous == raw, so the view is 1.6.3's prediction)
  and with the continuous one only near the poles. The pole blend's rate memory no longer leaks past the exit.
  `u165b_truth.py` (now also all-pose error and the step at predictor switches), error to the head 50 ms later over
  all 1.6.3 reference poses, 1.6.3 vs new: lp4 vr360 mean 0.48/0.48 p95 0.98/0.99; run2 1.10/1.10, 2.95/2.95; S1o
  1.34/1.34, 1.80/1.80. Poses over 0.5 deg from 1.6.3 on vr360 predict: 0 on all three (were 5/5/2). Web predict
  unchanged (lp4 1 pose, run2 1 pose; error equal to 1.6.3's: 1.90 / 2.59). Acceptance 1: 0 jumps (26 of 28 green,
  the 2 red are web predict acceptance 2 under the old 0.5 rule -> step 2). Cost of the instant switch: view step at
  a switch (|pitch| crossing 60) max 3.10 deg lp4 (head 0.63 there; slow-head max elsewhere 1.55), run2 2.14 (1.87),
  S1o 2.16 (2.31): the dropped blend-drift error, well under 20. Not covered by a fixture: past the pole in the
  60..64 band the continuous predictor's yaw rate can carry the 180 deg turn (up to the 300 deg/s clamp, 15 deg at
  50 ms) and snap back at the exit (stage C to judge).
- [x] 2. acceptance 2 for predicted paths by the lead's rule (`test_away_from_the_poles_the_view_is_163s`): raw
  paths <= 0.5 deg as before; a predict path passes at <= 0.5, else over its poses > 0.5 the error to the real head
  50 ms later (this output's raw path at the first pose >= t + 50 ms) must be <= 1.6.3's + 0.05 deg in mean and p95
  (`TRUTH_AHEAD_US`, `TRUTH_SLACK_DEG`). 28 of 28 green; ruff clean. The rule's own NEG: on the pre-fix player
  (1ae6142, `neg_control.py --files eyepiece-pc/vr360/player.py`, `-k "away and vr360-predict"`) lp4 and run2 fail
  (run2 mean 1.88 p95 3.22 vs 1.6.3 1.64 / 2.83), S1o passes (new was nearer): NEG OK.
- [x] 3. touched-module tests: `tests/test_vr360_*.py` + `tests/test_web360_*.py` without `test_web360_selftest.py`
  (venv 3.11): 431 passed, 14 skipped, 0 failed, 721 s (the browser-session files take ~35 s per test: a run
  under `timeout 580` is cut, budget 13 min). ruff clean on the 6 product files, the tests, the helper, the 2 tools.
- [x] 4. NEG: `neg_control.py --ref 02d7928 --files <the 6 product files> -- pytest tests/test_u165_look.py`:
  NEG OK, 5 failed 23 passed on the old files (acceptance 1: lp4 web360 predict / raw, lp4 vr360 predict, s1o web360
  predict / raw: the same 5 as stage A on main); files restored, tree clean. With the new files: 28 of 28.
Stage B done: next is C (review + adversary). Open for C: the predictor switch step (3.1 deg max on the fixtures)
and the uncovered past-the-pole 60..64 band (above).

### Stage B3 (07.12, opus): lead 35 decision after HOLD
Commits fe16eaf (steps 1+2), 21db1dd (tests), fff210c (m3). Tool `docs/wip/train-165/u165b3_measure.py [fixtures]
[synthetic] [worn] [old]` prints every number below.
- Step 1, what each page builds its camera from (the repo's models; the live pages are not reachable here):
  YouTube `setSphericalProperties({yaw, pitch, roll})` and DeoVR direct (the player's own camera function on
  [yaw, 90 + pitch, roll]) both rebuild camera = Ry(yaw) Rx(pitch) Rz(roll) (`tests/web360_fixture/sharedCanvas-fixture.js`
  `ypr`, YouTube clamps pitch to +-90) -> `Adapter.rotation = True`: they get the recentred head exactly
  (`view_math.exact_view`: head_pose angles after the zeros with the residual back in, the Euler form with pitch in
  [-90, 90], at the pole itself the previous yaw kept), the same rotation as the 360 player. DeoVR gyroscope fallback
  (eased, ignores roll) and the simulator (gsfpv-v03 `apps/fly/src/play/head-look.ts` at ac84c462: body * Ry(-yaw) *
  Rx(clamp(uptilt + pitch, +-89)) * Rz(-roll), yaw clamped +-90, pitch +-60, roll +-45) take numbers only ->
  `rotation = False`: the continuous angles (step 2).
- Step 2: `view_math.pole_start(c)`: blend start 60 for c >= -0.5, smoothstep down to 30 at c = -1; pass-through
  (residual None) while the weight is 0. The circle (roll 180) moved from raw 61.7 (28.3 deg past) to raw 48.1
  (41.9 deg past): 15 deg beyond the owner's 26-27.
- Fixtures, 0 jumps on all 18 cases. Max view step while the head < 2 deg (lp4 / run2 / S1o): web360 raw (yaw/pitch
  page) 11.74 / 1.19 / 2.03 (e5287dd 8.48 / 1.19 / 2.03); web360 predict 11.74 / 2.40 / 3.88; web360 rot raw 1.19 / 1.28
  / 1.35; web360 rot predict 13.08 / 4.10 / 3.65; vr360 raw 1.19 / 1.28 / 1.35; vr360 predict 3.39 / 2.14 / 2.31.
- Picture vs head after R (1.6.3's zeros, `rp.head_after_r`), |raw pitch| > 60, max (p95): web360 rot raw and vr360
  raw 12.10 (12.01) / 0.00 / 0.00; rot predict 18.49 (12.34) / 5.76 (3.21) / 8.59 (4.99); vr360 predict 13.10 / 5.53 /
  5.38. lp4's 12.1 = 2 x its R pitch zero 6.05: past straight down the tilt axis follows the top of the head's
  heading, 1.6.3's the forward vector's (opposite there). M1 (forward of the yaw/pitch page vs the head): max 64.3 /
  53.7 / 42.9, p95 46.4 / 43.9 / 42.4 (e5287dd 64.3 / 53.6 / 42.9): unavoidable for a numbers-only page that must not
  jump; test `test_yaw_pitch_page_looks_where_the_head_looks_as_measured` holds these + 1 deg.
- Synthetic: slow nod 30 deg past straight down, roll 0 / 5 / 20, web360 raw: max step 0.20 / 0.20 / 0.31 (e5287dd 180
  / 112 / 30); lying back 30 past up 0.20 (180); R at -20 then the nod, vr360 raw 0.20 (40.2); spin at -89 and roll at
  -80: 0 jumps. Physically unavoidable for a yaw/pitch page: a nod 45 deg past straight down crosses the circle: web360
  raw one 180 deg step (no test asks it; rot and vr360 raw 0.20). Goggles worn +-2 / 4 / 6 deg pitched on the face:
  72 of 72 runs 0 jumps (3 fixtures x 6 offsets x web360 raw / predict, rot predict, vr360 predict).
- Minors: m3 the player restarts its goggles'-numbers predictor at the goggles' own flip, doc fixed: fast exit 150
  deg/s roll 0, vr360 predict step 5.86 -> 3.56. m1 same exit with roll 30: 9.28 -> 7.71 (the rest is the two
  predictors' rate memories at the switch). m2 NOT fixed: at the new circle (nod 45 past, head 0.2) vr360 predict
  10.92, web rot predict 15.16 (Euler rates of the blend's yaw swing); fix = predict the rotation's angular velocity
  near the poles (left to the lead: 15 deg beyond the owner's reach, under 20). m4 lane text fixed.
- Tests: `test_u165_look.py` + `test_u165_look_adv.py` 55 of 55 (acceptance 1 and 2 over 6 paths, picture test,
  M1 test, adversary 9 of 9: no xfail). Truth check unchanged (lp4 vr360 mean 0.48 / 0.48, p95 0.98 / 0.99). ruff
  clean on the 6 product files, tests, harness, tool. NEG `neg_control.py --ref 02d7928 --files <6 product files>`:
  NEG OK, 11 failed 44 passed (acceptance 1 x5 as stage A + adversary 6). NEG `--ref e5287dd`: NEG OK, 11 failed
  (picture test x3 + adversary 8).
- Module tests (`tests/test_vr360_*.py` + `tests/test_web360_*.py` without `test_web360_selftest.py`, venv 3.11,
  725 s): 424 passed, 14 skipped, 7 failed: `test_web360_pump.py` x3 and `test_web360_lat.py` x4 replace
  `pose_map.site` by a 3-argument lambda. Fixed in `session._send` (the residual goes only to a whole-rotation page
  near a pole; else `site(y, p, r)` as before); then those two files 13 of 13 and the lane files 55 of 55. The full
  module run was not repeated after that one-call change.
- Finding for the lead: in this page model 1.6.3's numbers on a whole-rotation page are already continuous as a
  picture (the rot paths pass on 02d7928). The owner saw DeoVR jump, so his DeoVR page did not rebuild Ry Rx Rz with
  this roll sign: the gyroscope fallback, or a mirrored roll (reading the fixture's `ypr` in three.js axes, camera
  along -z, gives Rz(+roll) = the head's roll mirrored; `SITE_SIGN` measured yaw and pitch only). Not verified: which
  adapter ran in lp4 (not found in r5-c4/lp4), the roll sign on youtube.com / deovr.com. The live check must tilt the
  head at level (horizon direction) and look far down and turn on YouTube, DeoVR and the simulator.

### Stage B4a (live conventions, 07.12)
Tool `docs/wip/train-165/u165b4_live.py [deovr] [youtube] | fit FILE | conv` (headless Chrome, temporary profile,
the product adapters; 0 browser processes left). Evidence: `U:/Temp/goggles-video/train-165/b4/`
`u165b4_live-deovr-20261207-093957.json`, `u165b4_live-youtube-20261207-093957.json`, `u165b4_live.log`.
- DeoVR (deovr.com/00ypyv, direct hook armed by `sites.open_adapter`, self-check passed). Hook names `Mf` (camera),
  `Ot` (copy), `wf` (eased), `Cf` (target), `J` (camera object: NOT three.js, quaternion and matrixWorld are plain
  arrays). `Mf(isGyro, t)` with t = [alpha, beta, gamma, orient], degrees to radians; the desktop branch (isGyro false,
  our call) sets Euler x = beta - 90, y = alpha, z = -gamma and builds the target quaternion `Cf` with order `YXZ`;
  the phone branches (iOS / Android) use other forms. So camera = Ry(alpha) Rx(beta - 90) Rz(-gamma); our numbers
  alpha = yaw, beta = 90 + pitch, gamma = roll give Ry(yaw) Rx(pitch) Rz(-roll).
- Grid 4 yaw x 8 pitch (-89..80) x 6 roll (0..180) = 192 of 192 read back (camera quaternion after the copy, and
  matrixWorld). Max residual deg (raw / constant left offset / right offset), same on the quaternion and on matrixWorld:
  A+ Ry Rx Rz(+r) (the fixture page) 180 / 180 / 180; **A- Ry Rx Rz(-r) 0.000 / 0.000 / 0.000**; B+ Ry Rx Ry(+r)
  180; B- 180; C three.js DeviceOrientationControls (Ry Rx(90+p) Rz(-r) Rx(-90)) 180; generic search over 576 axis
  orders / signs / offsets: only A- and its exact equivalents reach 0.
- Pair test (head yaw 30, both Euler forms as `PoseMap` page numbers): pitch -95 / -100 / -110 / -120 with roll
  0 / 10 / 30: 0.00 deg in all 12; the goggles' own flip pair at -89.9 (0.2 deg apart as a head): 0.20 in all 3.
- Pictures (prediction from the measured camera): roll +10 at pitch 0: predicted 10 ccw, measured rotation +10.0
  (NCC 0.97, 0.48 unrotated); pitch +5: predicted 5 down, measured 4.96 down; yaw +5: predicted 5 right, measured 4.99;
  roll +10 at pitch -60: measured +10.0 (0.96); the pair (head 30, -100, 10) in both forms: the same picture
  (rotation 0.0, NCC 1.00, shift 0.0).
- YouTube (tR8ZtyhSDYw, `setSphericalProperties`, held at 480p, paused, `getSphericalProperties` reads back exactly
  what was set, no clamp at roll +-30, pitch +-60 / +-89 / +-90, fov 100). Roll is a rotation about the view centre with
  the OPPOSITE sign: roll +30 turns the picture 30 clockwise, -30 counter-clockwise (pitch 0: NCC 0.998; pitch +60:
  0.996). Camera = Ry(yaw) Rx(pitch) Rz(+roll) = the fixture page's form. Pair: at pitch +90 (30, 90, 10) and
  (210, 90, -170) give the same picture (rotation 0.0, NCC 1.00); at +89 they are ~2 deg apart (shift -1.4 / 1.9 deg),
  as that formula says. Looking down could not be measured: this video is black below about -47 (luma 0..0 at pitch
  -60 / -89 / -90, also after a replay); straight up used instead. Player script: base.js (3.35 MB) has roll next to
  pitch only in a spherical-metadata parser; the camera build was not found by name (one search, stopped there).
- Which sign is the head (`conv`, the owner's fixtures built as each page): DeoVR form Ry(-y) Rx(p) Rz(-r): lp4 0
  steps > 20 deg in one sample, max 0.76; YouTube form Rz(+r): lp4 5 steps, max 142.19 (run2 5 / max 27.09 vs 1 / 25.44;
  S1o 9 / 176.75 vs 1 / 65.45; the single DeoVR-form steps in run2 / S1o not looked at, maybe log gaps). The head is
  DeoVR's form; YouTube mirrors roll.
- Meaning for 1.6.3: DeoVR direct gets the head exactly (PoseMap's -yaw, pitch, +roll into Ry Rx Rz(-r)): continuous
  through the flip by construction, B3's finding holds there, so the owner's DeoVR jumps in R5 do NOT come from the page
  convention (next suspects: 1.6.3's predictor extrapolating raw Euler numbers across the flip, or the hook lost to the
  yaw/pitch gyroscope path during the run; neither checked here: lp4 logs no page numbers). YouTube in 1.6.3: the horizon
  tilts the wrong way at level, and near straight down the view spins with the goggles' yaw / roll swing (lp4 max 142).
- Meaning for the B3 code: `Adapter.rotation = True` + `exact_view` is right for DeoVR as it is. For YouTube it sends
  the same head numbers with roll +1: still mirrored, so the B3 build still spins near the pole wherever the residual
  roll is large, and the picture tests (which model a rotation page as `view_math.rotation_matrix`, the head) do not see
  it. `tests/web360_fixture/sharedCanvas-fixture.js` models YouTube's Rz(+roll), not DeoVR's.
- Recommended fix: (1) YouTube sends `roll: -r` (adapter JS, one place; or a per-adapter roll sign used by
  `PoseMap.site`): then YouTube = DeoVR = the head, both whole-rotation pages continuous by construction, horizon right.
  (2) DeoVR direct: no change (no quaternion route needed: residual 0.000 over the grid incl. pitch +-89, roll 180).
  (3) Tests: build each page with its measured formula from the numbers its adapter sends (DeoVR Rz(-sent roll),
  YouTube Rz(+sent roll)); lp4 0 steps > 20 on both; NEG: 1.6.3's YouTube numbers fail (5 steps, max 142). The fixture
  page gets Rz(-roll) (DeoVR) with the YouTube sign as an option.

### Stage B4b (07.12, opus): YouTube roll, pages as measured, 1.6.3 DeoVR replay
Commits e71311a (step 1), this one (step 2). Tool `docs/wip/train-165/u165b4b_replay.py CODE_DIR LABEL | steps`, log
`U:/Temp/goggles-video/train-165/b4/b4b-replay.log`.
- Fix: `sites.PAGE_ROLL_SIGN = {'youtube': -1.0}` in the conventions block, applied in `Adapter.set` (the one place
  every pose goes through); DeoVR unchanged. Test harness: `_RealPage` drives the product's own `DeoVRDirect` /
  `YouTube` adapter on a fake CDP wire, parses `__ggl.s(y, p, r)` and builds each page by its measured camera
  (`PAGE_CAMERA_ROLL` DeoVR -1, YouTube +1; `PAGE_JS` asserts the adapter JS still passes y, p, r as modelled). Paths
  `web360 deovr / youtube predict / raw` replace `web360 rot *`; acceptance 1, 2 and the picture test run over both
  pages (YouTube's acceptance 2 compares with 1.6.3's numbers as the head: 1.6.3 showed YouTube mirrored). Fixture page
  `ypr` = Rz(-roll) (DeoVR), its YouTube player calls `ypr(-roll)`; `test_web360_sites` YouTube read-back roll = -3.0.
- Tests: lane files 70 of 70 (55 + 15 YouTube). NEG `--ref b535bff --files sites.py -k youtube`: NEG OK, 15 failed;
  `--ref 02d7928 --files <6 product files> -k youtube`: NEG OK, 15 failed. ruff clean on touched files.
- 1.6.3 DeoVR replay (git archive 02d7928, its own `Web360Session._send` + `sites.DeoVRDirect.set` on the wire, into
  Ry Rx Rz(-gamma)); max picture step while the head < 2 deg, all three fixtures 0 steps > 20 deg in every variant:
  lp4 R on: predictor 50 ms 15.13, 60 ms (R5's live horizon, console "head pose 60 ms ahead") 18.14, raw 12.31; R off:
  15.14 / 18.15 / 0.76. The big ones sit exactly at the owner's two raw flips: GO+48.21 18.1 (+48.17 14.4), GO+73.67
  18.0 (60 ms); raw with R GO+48.18 12.3, +73.64 10.1. So both parts make a snap at the flip (predictor up to 18 deg,
  the R pitch zero on Euler numbers 12 deg = 2 x 6.05), together not more than the predictor alone; with both off the
  goggles' flip is invisible on DeoVR (0.76). run2 / S1o: predictor 60 ms 17.05 / 18.07, raw 1.28 / 1.35.
  Plainly: in the measured DeoVR model 1.6.3 shows NO jump over 20 deg on lp4; what it shows at the owner's two flip
  moments is an 18 deg snap within 10-40 ms. Whether that snap is what he called "перескакивал" (he reported a jump
  "на какой-то угол") cannot be settled offline; the lane removes it (lane lp4 raw 1.19, no step > 10 near the flips).
- Lane on the same replay: lp4 R on predictor 50 / 60 ms 13.08 / 16.08, raw 1.19; run2 4.10 / 4.92 / 1.28; S1o 3.65 /
  4.66 / 1.35. lp4's 16.1 is at GO+89.74 and +90.99 (raw pitch +64..67, roll -128 / +124: bent past straight up),
  the rotation-page predictor on Euler rates near a pole = m2 (open, lead 36: not in this stage); at 60 ms it is 16.1,
  not the 13.1 B3 measured at the replay's 50 ms.
- Decision 4: run2's 25.44 and S1o's 65.45 single steps are segment joins of the trimmed fixtures, not the head: the
  head step at the same sample is the same (25.44 at run2 k 1770, 65.45 at S1o k 269) with dt 22600 ms / 23280 ms
  (median 10 ms); the next step 0.01 / 0.34.

### Stage B5 (07.12, opus): review 36 M1 + m2-m5
- M1 fade band (scratch `b5band.py`: max picture step while the head moves < 2 deg; DeoVR direct = YouTube by
  construction): no fade lp4 / run2 / S1o at 60 ms 16.08 / 4.92 / 4.66 (50 ms 13.08 / 4.10 / 3.65). Web: the pose
  ahead blended back to the raw one (`predict.faded`, after `Predict.pose`, whose API stays: the first module run
  failed `test_web360_simpose` on a 6th argument with the horizon scaled inside it); vr360: the horizon scaled (linear
  predictor: the same thing). Band 60-80: lp4 12.40 at 60 ms (over the rev2 bar 10: lp4's snap sits at raw pitch
  64-67 bent past straight up, where 60-80 still keeps 75 % of the lead). 60-70 (chosen): 8.19 / 2.54 / 3.31 (50 ms
  6.40 / 2.04 / 2.77; scaling the web horizon instead gave 6.64 at 60 ms). 60-65 (horizon scaled): 1.46 / 2.54 / 3.31,
  but a fast pitch (200 deg/s, 12 deg lead) loses the whole lead within 5 deg = 25 ms, the picture runs back ~5 deg a
  sample; 60-70 halves that. Start 60 = POLE_FROM: below it the prediction is the lane's / 1.6.3's (acceptance 2).
  vr360 player (60 / 50 ms): lp4 4.06 / 3.39 at raw pitch 60 (below the band, unchanged by it), run2 2.47, S1o 2.51.
- Error to the real head a horizon later (u165b_truth rule; scratch `b5truth.py`, log
  `U:/Temp/goggles-video/train-165/b5/b5-truth.log`; mean / p95 deg, lp4 / run2 / S1o). Away from the poles
  (acceptance-2 rows): lane = 1.6.3 within 0.01 on every predicted path at 50 and 60 ms, e.g. DeoVR direct 60 ms
  0.64/1.36 vs 0.63/1.37, 1.25/2.52 vs 1.26/2.57, 1.35/2.18 vs 1.35/2.18; vr360 60 ms 0.58/1.18, 1.30/3.49, 1.49/2.26
  (1.6.3 the same); largest view difference to 1.6.3 there 0.80 (web 60 ms), 0.01 (vr360). Near the poles (|raw pitch|
  >= 60, fade vs no fade, 60 ms): DeoVR direct 1.39/3.46 vs 2.03/7.46, 1.67/4.24 vs 1.61/4.82, 1.29/6.18 vs 1.34/7.73;
  vr360 1.28/2.96 vs 1.36/3.56, 1.66/4.15 vs 1.56/4.59, 1.29/6.18 vs 1.12/6.27; yaw / pitch pages 2.39/10.36 vs
  2.20/10.36, 1.32/3.69 vs 0.71/2.21, 1.55/6.25 vs 1.08/5.24 (their numbers move by the pole blend, which the predictor
  followed; the price of no snap on the rotation pages, the same horizon is used for all pages).
- m3: acceptance 1 and 2 also at 60 ms (`rp.LIVE_PATHS`, 24 cases), 1.6.3 reference `tests/data/u165_ref163_60.csv`
  (git archive 02d7928 = 56ac368's eyepiece-pc; the same code reproduces `u165_ref163.csv` bit for bit, 909 rows).
- m4: `rp.SITE_TO_HEAD` literal (-1, +1, +1) in `page_matrix`; `test_a_joint_wrong_site_sign_change_fails_the_picture_check`
  (both tables' yaw flipped: picture error > 30 deg on DeoVR and YouTube). m5: `Player360._take_pose` drops a non-number
  sample (holds the view). m2 kept, pinned by `test_r_past_the_flip_looking_down_then_level_is_163` (after R (180, -4, 0);
  level = 1.6.3 (180, 88, 0), web DeoVR and vr360).
- m1 (lead 36): numbers pages 11.7 deg at GO+90.96 accepted: under 20, physically limited for yaw / pitch-only pages.

### Stage B6 (07.12, opus): Quest behaviour after L36-4
Why: L36-4 run 2 (Andrey wearing Goggles 3, DeoVR, candidate 1.6.5 no. 1 = b66eff5's pose path): the tester pressed R
at GO+20 s with the head at pitch -87.6 (roll 110); `_key('recentre')` took it as the pitch zero and the level head saw
the page ~87 deg higher. Andrey: «Нахрена какие-то центрирования нажимать? Я знаю, что в Oculus Quest всегда видео
работает корректно. Никаких центрирований не надо там нажимать.» Evidence copied to `U:/Temp/goggles-video/train-165/b6/`.
- Product: `sites.PoseMap` has no `pitch0`; `recentre(head_yaw)` = R, final at once; `front_due()` at every `_engage`
  (all of: a new film or page, back after an advertisement, a reload after a player error go `_disengage` -> search ->
  `_engage`), `follow_front(yaw, pitch)` on every pose in `_send` on the continuous head (`PoseMap.head`): takes a due
  front; at |pitch| >= `FRONT_PITCH_MAX` 60 the front is provisional (the top of the head's heading) and the first pose
  under 60 takes it again (one step of the heading change while the head was down). The step wave keeps front 0. R:
  `recentre(PoseMap.head(*raw)[0])`, line `FRONT_LINE` 'web360: front reset (turn only; up/down and tilt follow
  gravity)'; `KEYS_LINE`, `SIM_ON_LINE`, module docstring say it. vr360 `Recenter`: no pitch zero, front in the
  continuous yaw (the 1.6.3 `zero_shift` raw-yaw zero removed from `Player360`), start near a pole provisional, R final.
- Replay `docs/wip/train-165/u165b6_l364.py --cut 20 85 --write` (fixture = 6496 rows 20..85 s after the R, the R pose
  in the header; the tester's head-level set |pitch| <= 15 = 1276 rows, his numbers reproduced): `web360 deovr
  predict@60` b66eff5 17 jumps, level |page pitch - head pitch| median 86.7 max 98.9 -> B6 0 jumps, median 1.3 max 11.3
  (= the tester's "no R"). deovr raw / youtube@60 / vr360@60 / vr360 raw: 0 jumps, median 0.0-1.4.
- Found, not R's: the yaw / pitch NUMBERS pages (`web360 raw`, `web360 predict@60`: DeoVR gyroscope fallback, the
  simulator) have 15 jumps on this fixture on both b66eff5 and B6, at raw pitch -48 roll -178 (the head ~130 deg below
  level, bent far past the nadir): review 35 M1's topology limit; pinned as a bound of 15 in `YAW_PITCH_JUMPS`. The
  live DeoVR path (direct) has 0. Lead decides.
- Worn pitch (goal 4), from `web360-pose-run2.csv` (GO row 256 14:21:05.73, R row 2279 GO+20.26 s): Andrey did not hold
  "straight" for 30 s (the lookdown started early): GO+0..3 s pitch median -16.4 (p10 -30.2, p90 -5.7, max -5.2);
  GO+0..5 s -14.2; GO+0..20 s -27.5 (p10 -75.0, p90 -10.5). Still (turned < 5 deg in 1 s) and level (|pitch| < 25)
  phases in the whole run: two, GO+2.0 s 1 s at -6.1 (-6.8..-5.2) and GO+8.5 s 1 s at -21.0; together median -13.8,
  IQR -21.0..-6.1. No still straight-ahead phase after GO+8.5 s. The offset cannot be separated from where he chose
  to look: the one still second nearest level reads -6.1 (about the 5 deg line); one second is not a measure, so no
  fixed correction added (brief); a worn check with a held straight-ahead phase would settle it.
- Old tests changed (they pinned u164-pose's R pitch zero, which Andrey's words now overrule):
  `test_web360_pose_level.py` 3 tests rewritten (R turns the front only; pitch from gravity); `test_web360_simpose.py`
  R line and 'Shift+R front only'; `test_web360_session.py` live R line; `test_vr360_math.py`
  `test_recentre_key_turns_the_front_only` and the NaN one (no pitch zero to protect); `test_u165_look.py`
  `test_recentre_keys_and_lines` (R wants keep the pitch), `test_whole_rotation_pages_show_the_head` limit 0.01 for
  lp4 too (was 2 x 6.05 + 0.1 for the R pitch zero), M1 bounds lp4 53.3 / 41.4 (measured 52.3 / 40.4; was 65.5 /
  47.6); `test_u165_look_b5.py` m2 -> `test_r_past_the_flip_looking_down_then_level_turns_the_front_only` (was the
  pinned (180, 88, 0) = the L36-4 failure). Harness `u165_replay.py`: `head_after_r` without pitch zero;
  `load_ref163` gives 1.6.3's R pitch zero back (lp4 + p0) so acceptance 2 still means "nothing else changed";
  `vr360_views` pins a no-R fixture's front to the first pose's yaw like the web replay (S1o starts at pitch -69).

### Stage B7 (07.12, opus): the front after an ad, a stale pose, goggles on the desk
Andrey 07.12: «…чтобы не нужно было пользователя заставлять еще что-то нажимать, чтобы видео корректно открывали.»
- M1: `_engage` computes `again = _same_page(url, self._ad_url)` before the front; `again` takes none (the same film
  after a mid-roll ad keeps its front); `_ad_url` cleared where it was. Pre-roll: `_ad_url` is set only from track,
  so a pre-roll ad's film takes its front (tested). m1: `_pose_fresh(pt)`, `FRONT_POSE_AGE_S` 0.5 (pt = the PC's
  receive time, `_pose_meta`), checked at engage and in `_send`; unknown age (no meta) counts as fresh.
- m2 measure (`u165b7_still.py`): desk = run1 stand (56 432 rows, 565.3 s; the brief's 54 037 = the tester's count
  at 14:02:16). Desk windows > 0.1 deg: 92 of 5638, in five events; all but one <= 0.159 deg; the one at 95.4-103.0 s
  after tracking on (~13:54:50) reaches 4.249 deg and moves pitch -3.84 -> -2.25 for good (a touch or the stand
  settling; the journal polled once a minute and does not record it). Without that event desk max 0.159: worn min
  0.434 / 0.159 = 2.7, still under 3. Worn min is run2 GO+108..113 s (pitch -79, roll -60: looking down, still); the
  fixtures' minima 1.4-6.3 (they are cut around |pitch| > 60). Run2 has no desk -> pick-up: before GO (2.6 s) the
  goggles moved 1-7 deg/s at pitch -32 (in the hand or on the head), so no pick-up to tune a settle rule on.
  Decision: not implemented (brief: only if worn min >= 3x desk max). R stays: the texts say it is optional, for a
  front not where you want it, e.g. the goggles were not on the head as the film started.

## Cost notes
- Stage B7 (opus, ~40 replies): most turns went to waiting (13-min module run, then the u165-texts gates run's 36-min
  G4 before the merge was allowed: ~12 polls of 175 s); the code fixes took 3 and the measure 3. Giving the worker
  the gates' expected end time, or letting the lead merge texts after the gates, would have saved ~10 replies; the
  venv313 has no numpy (measure scripts need C:/Python313/python.exe), one reply.
- Stage B6 (opus, ~40 replies): most turns went to the ripple through old tests and the harness (lp4's R pitch,
  S1o's start at pitch -69 hitting the new deferral in the player); a list of every test that touches `recentre` /
  `pitch0` / `head_after_r` in the brief (one grep) would have saved ~4 replies. The tester's level set
  (|pitch| <= 15) was not written in analysis-run2.txt: one more reply to find it.
- B5 review-2 minor (opus, ~10 replies): most turns went to building a NEG ref for a patch that is not in any commit
  (temp blob + `GIT_INDEX_FILE` + `commit-tree`); a `--patch` option in neg_control.py would have saved ~2 replies.
- Stage B5 (opus, ~38 replies): most turns went to the two 13-min module runs (polls of 170 s; the second because a
  signature change broke a stub in a test file outside the lane) and to a shell-built edit that turned the newline escapes of a test helper into
  line breaks;
  running `grep -rn "predict.pose\|\.pose = " tests/` before changing a product signature, and a lane note "module
  run = 5 polls of 170 s", would have saved ~8 replies.
- Stage B4b (opus, ~30 replies): most turns went to waiting for the 13-min module run (foreground waits are moved to
  the background after 180 s, so 3 polls of 170 s) and to re-running the replay tool to add the 60 ms horizon and
  step locations; the R5 live horizon (60 ms) written in the lane plan, and a harness helper that replays at a named
  horizon and prints the top steps with GO times, would have saved ~4 replies.
- Stage B4a (opus, ~25 replies): most turns went to the DeoVR camera not being three.js (first run read 0 of 192: the
  condition threw on `.toArray()`) and YouTube's black nadir and quality switch; a line in sites.py "J.object.quaternion
  / matrixWorld are plain arrays; the test video is black below -47" would have saved ~5 replies.
- Stage B3 (opus, ~38 replies): most turns went to finding what each page builds its camera from (sites.py, the
  fixture page's `ypr`, the simulator in gsfpv-v03) and to the measure tool; a table "page -> camera formula, file:line"
  in the lane plan would have saved ~5 replies. The fixes themselves took 4.
- Stage C (opus, ~30 replies): most turns went to the synthetic-path and worn-offset replays (5 scratch scripts); a
  helper in `tests/u165_replay.py` that replays a list of rotations and perturbs a fixture would have saved ~4.
- Stage B worker 2 (opus, ~22 replies): most turns went to waiting for the vr360 + web360 module run (12 min; my
  first try under `timeout 580` with a rerun fallback was cut twice and wasted ~20 min); a line in ENV.md "module
  tests take 12 min, run them in background with -v to a log" would have saved ~6 replies. The fix itself took 2.
- Stage B worker 1 (opus, ~31 replies): most turns went to the past-the-pole singularity (found only by running the
  tests) and to the acceptance-2 predict-path deviations; a lane plan saying "past straight down exists in all three
  fixtures (goggles' roll ~180 at pitch -60..-90)" and a ready scan / truth-check script would have saved ~8 replies.
- Stage A (opus, ~25 replies): most turns went to finding which product entry points the tests must drive (session,
  player constructor, keys) and to the 90 s full-log convention scan; a lane plan naming the test entry points and a
  ready trimmed fixture would have saved about 6 replies.

### Lead 35 decision after stage B (07.12 ~01:30)
- Acceptance 2 on PREDICTED paths: pass when the deviation from 1.6.3 is <= 0.5 deg OR the error against the real head 50 ms later (u165b_truth.py) is not worse than 1.6.3 (mean and p95, +0.05 deg). The web predicted paths (0.59 lp4, 0.61 run 2, error vs truth equal to 1.6.3) are ACCEPTED by this rule. Raw paths keep <= 0.5 deg.
- vr360 predicted path: a real regression (lp4 mean 0.78 vs 0.38 against the real head) -> fix it (the predictor must not carry the pole blend after the head comes back: e.g. predict on raw angles in the pass-through zone, or reset/blend its state when leaving the zone), then the same rule.

### Lead 35 decision after review C = HOLD (07.12 ~02:15, review `C:/dev/ggl-wt/review-35/review-u165-look.md`, adversary tests on branch u165-look-adv 2c9a3fa)
- Stage B3 (opus). Step 1: find, for each page path (DeoVR hook, YouTube, ShramkoGSFPV simulator; `web360/sites.py` and the injected page code), what the page builds its camera from (yaw/pitch only, or yaw/pitch/roll in which order, or a quaternion). Where the page takes the full rotation: send the head rotation itself in the page's own convention, choosing among equal Euler forms the one nearest the previous sample, so the PICTURE (the rotation the page rebuilds) is continuous by construction even where the numbers flip. Measure at picture level: angle between the page's rebuilt camera and the head (after R), and its step between samples.
- Step 2: where a page takes yaw/pitch only: take the reviewer's fix direction (blend starts earlier for heads near upside-down, 60 down to 30, jump moved to ~42 deg past straight down), add the M1 metric (angle between page forward and head forward) as a test with the numbers you reach, and report them.
- Merge u165-look-adv (2c9a3fa) and make its tests pass; a case that is physically unavoidable for a yaw/pitch-only page is explained in Status with numbers, and the lead decides.
- Fix minors m1-m4. Away from the poles everything stays within the existing acceptance (1.6.3 within 0.5 deg).

### Lead 35 after stage B3 (07.12 ~03:20)
- In R5 (lp4) DeoVR ran the DIRECT HOOK (`web360: deovr direct hook passed`), not the gyro fallback. Stage B3 found that on the fixture page model 1.6.3 numbers already give a continuous picture on a full-rotation page, yet the owner saw jumps -> the real deovr.com camera convention differs from the fixture (roll mirrored or another order). NEXT (stage B4, no goggles needed): measure the LIVE page conventions in Chrome over CDP on this PC: load the DeoVR film page (and YouTube 360), call the same hook the program uses with test angles (pitch sweeps through +-90 with roll 0/+-30, yaw turns while looking down), read back the page camera world matrix/quaternion, derive order and signs; fix `Adapter.rotation` / `exact_view` for the real pages if they differ; then m2 (predict the rotation angular velocity) and the full module run. Then a second review read (blocker/major), a candidate of the next train, and a worn check covering head tilt at level + look down + turn on DeoVR, YouTube and the simulator.
