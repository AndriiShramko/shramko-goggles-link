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
- [ ] P1
- [ ] P2
- [ ] P3
- [ ] P4

## Cost notes
