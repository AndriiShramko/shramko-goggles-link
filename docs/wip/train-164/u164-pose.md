# Lane u164-pose: level head = level view; R recentres pitch too (lead 32, 06.12)

Base `train-164` (65b9576). Rules `docs/wip/train-plan/00-common.md`; code map `docs/agent-map.md`; train plan
`docs/wip/train-164/00-plan.md` (owner's words 06.12 ~15:00). Contract with the simulator:
`docs/wip/train-163/00-plan.md` section "Contract with the simulator" (git show origin/train-163:...).

## Problem (owner, 06.12, Goggles 3 worn, 1.6.3)
"I put the goggles on level, and in the simulator I look at the floor, though I look straight ahead. The same with 360
video: I look at the horizon and see the lower part of objects." The yaw zero is the head at session start (R re-zeros
yaw); pitch and roll are "measured from level" (lead 30). So either the goggles' pitch has an offset (IMU/display mount
angle vs the wearer's straight-ahead), a sign/axis error, or the site adapters add one.

## Items
1. P1 Find the pitch path end to end with file:line: where the head pose comes from (the receiver on the goggles ->
   PC; which quaternion/Euler, which axes), `session.py` pose map, `posestep.py`, `predict.py`, the DeoVR adapter and
   the simulator adapter in `sites.py`. Check sign and axis order against the contract (pitch > 0 = head up).
2. P2 Data we already have: our G8 runs of 06.12 (goggles lying on the desk, not worn): run logs under
   `U:/Temp/goggles-video/train-163/` (find pose lines) and `%LOCALAPPDATA%/ShramkoGogglesLink/logs/` — what pitch/roll
   the goggles report lying flat. A flat goggles on a desk = level optics; if they report a large pitch there, that is
   the offset. Numbers in Status.
3. P3 Fix: (a) R and Shift+R recentre yaw AND pitch (roll stays absolute from level: a tilted horizon is worse than an
   offset) to the current head pose, in both the 360 sites and the simulator; (b) if P2 shows a constant offset or a
   sign error, fix it at the source so a level head gives a level view without pressing R; (c) the simulator contract:
   if `pitch` semantics change, write the new line for the contract (the simulator side is another project: the lead
   tells it).
4. P4 Tests: recentre of pitch, the offset/sign fix with real pose samples from P2, the 360 and simulator paths; NEG.

## Never
Run the program or the launcher with any args, adb, USB. No push, no PR, no stash.

## Status
- [x] P1 pitch path, end to end (no added offset and no sign flip on our side: contract pitch = goggles pitch):
  1. Goggles: MCU (imu:2) attitude quaternion, relayed by dji_media_server; `quat_to_ypr` ZYX in natartos f51ba1d
     `mods/eyepiece/bridge/headtrack.c:103-114` (upstream comment: "+pitch = up ... verified on the device";
     clone `C:/dev/_upstream/natartos`, not in our repo). `eyepiece_bridge.c:141-153` `on_pose`: yaw re-zeroed on the
     goggles, pitch and roll "gravity-referenced and kept" -> `EP_POSE` (`proto.h:63-71`, + pitch = up).
  2. PC: `ep_protocol.py:41,99-102` `parse_pose`; `eyepiece_pc.py:1683-1692` `reader_loop` -> `stats['pose']`.
  3. `web360/session.py:179-186` `read_pose`; `:691-693` engage re-zeros yaw only; `:813-822` `_send`: prediction,
     then `PoseMap.site`; `:857-860` R / Shift+R (`SIM_KEYS` `:64`) re-zeroed yaw only.
  4. `web360/predict.py:169,242`: pitch + a rate lead (0 at rest, no offset). `web360/posestep.py:92-100`: test-only
     yaw step, pitch always 0.
  5. `web360/sites.py:32` `HEAD_TO_SITE` pitch +1; `:63-75` `PoseMap.site`: clamp only; `:37` `SITE_TO_CONTRACT`
     pitch +1 -> `sim_event_js` `:229-234`: simulator pitch = head pitch. DeoVR direct `:329-331` beta = 90 + pitch
     (90 = level look); YouTube `setSphericalProperties` pitch (`:180`). The G8 probe confirms the identity on the page:
     head pitch -4.51 -> simulator forward y -0.08 = sin(-4.5 deg).
- [x] P2 G8 06.12, goggles on the desk, not worn: 71 `headLook()` probes (`U:/Temp/goggles-video/train-163/
  {g8-release,g8-simpose}/probes/*.json`): pitch min -6.38, median -4.40, max -3.88; roll min -11.36, median -10.00,
  max -7.36. Status lines in `%LOCALAPPDATA%/ShramkoGogglesLink/logs/run-20261206-{024432,043432,044355}.log`: pitch -4
  (91 lines), -5 (39), -6 (49). Reading: roll -10 shows the goggles did not lie level, so -4.4 cannot be split into a
  mount offset and the resting angle, and 4 degrees alone does not explain "I look at the floor". No constant offset
  and no sign error proven -> P3(b) not applied (a guessed constant would be an unmeasured number). The offset is
  measured only worn: laptop S1/S2 (vault task, step 3b), pitch at "straight ahead".
- [ ] P3
- [ ] P4

## Cost notes
