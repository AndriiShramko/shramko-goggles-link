# Lane u164-res: the PC screen at 1920x1080 while streaming, on by default (lead 32, 06.12)

Base `train-164` (65b9576). Rules `docs/wip/train-plan/00-common.md`; code map `docs/agent-map.md`; train plan
`docs/wip/train-164/00-plan.md` (owner's words 06.12 ~15:00).

## Why
Owner: "do you lower the screen to Full HD before streaming? I need minimal latency". Since 1.6.2 the Quality screen has
"Switch to 1920x1080 while streaming" (window block `match_display`, `--match-display`), OFF by default. Measured in
1.6.2 on our PC (RTX 4090, 3840x2160 monitor at 30 Hz, Goggles 3): 12 % of one CPU core with it on vs 151 % off; 50-57
pictures/s vs 30-37. The 360 sessions (`--web360`) already switch to 1920x1080 on their own (`--web360-display=keep`
turns that off).

## Items
1. R1 Default ON for Goggles 3 when the PC screen is larger than 1920x1080 or not 16:9 (same conditions the option
   uses today); OFF stays possible on the Quality screen and by a console flag (find the existing negative form or
   add `--no-match-display`); Integra / Goggles 2 unchanged (not offered). A person who switched it OFF before keeps OFF
   (saved choice wins over the new default: check how settings store "never set" vs "off"; write it in Status).
2. R2 Make sure every way out restores the monitor's mode: Stop, window close, program error, the dead-man stop, a
   second Start while switched (read the 1.6.2 code and its tests; list each path with the test that covers it; add
   the missing ones). Windows that move at Start/Stop: one line on the Quality screen (exists? keep).
3. R3 Texts: Quality screen line (en, ru, uk, pl, tr keys), `docs/FAQ.md` and `docs/STATUS.md` lines "on by default
   since 1.6.4" (STATUS is the lead's at release: put the line in Status for the lead instead), the first-run notice
   if one mentions it.
4. R4 Tests: default resolution logic (new install, saved OFF, saved ON, Integra), restore paths; NEG against base.

## Never
Run the program or the launcher with any args, adb, USB. Change the display mode of this PC. No push, no PR, no stash.

## Status
- [ ] R1
- [ ] R2
- [ ] R3
- [ ] R4

## Cost notes
