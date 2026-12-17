# G8 live check of 1.7.1 (2026-12-14)

- Released installer: `ShramkoGogglesLink-Setup-1.7.1.exe`, built from `7b7a30a` by `build_release.sh`,
  SHA-256 `58d34a287ac344514a3cc32bf95c001a2b45442652b233075d7663726a866bdf` (from its `manifest.json`).
  `7b7a30a` = `d6a33f1` + a Linux CI test skip + the fix of the B2b defect found in run 1 (`33f7de2`).
- Run 1 used the earlier build of the same day from `d6a33f1`
  (SHA-256 `4b97d5a62d4d6fc610ae1741ad2b3849ce0c08ec908d384742166e91e1e875df`), with the owner at the goggles.
  Run 2 used the released installer with nobody at the goggles.
- Goggles: our DJI Goggles 3 (firmware 01.00.1600) by bus name `Goggles3-75..PF`; in run 1 our DJI Goggles Integra
  (`e3t-5V..NQ`) was on USB beside it. Every program call named its goggles with `--goggles`; the driver compared the
  other goggles before and after each step. Every program launch used a scratch app-data folder.
- Gates G1-G6 PASS on `d6a33f1` (G4: 7125 passed); CI windows-2022 and ubuntu-24.04 green on `7b7a30a`.
- Analog: v0.5.3-alpha from the signed list (serial 3) in run 2; v0.5.2-alpha in run 1.
- Evidence (logs, reads of the goggles, window screenshots) is kept privately; serial numbers are masked here.

## Run 1 (build d6a33f1, owner present)

| Step | What | Result |
|---|---|---|
| A1, A3 | DJI Assistant 2 open, PC screen Start in the window | question shown, default "Do not close it"; after No nothing started; when Assistant did not close, refusal text, nothing sent |
| A2, A2c | `--selfcheck` and the console with Assistant open | no service mode, goggles stay stock, Integra untouched |
| A3 (again) | Start with a Permanent analog session running | refused with B2b "The goggles are still starting" at uptime ~8600 s: defect, fixed in `33f7de2` |
| A12 | Analog FPV panel, Check on a Keep install made by other tools | "These goggles: Goggles3-75..PF"; Installed line (names 0.3.0-dev instead of v0.5.2-alpha); PC screen refused with the Keep text |
| A14, A15 | Remove from the panel | removed, start-up back, analog stopped in memory |
| A16 | PC screen Start after Remove, before the power cycle | started (no analog in memory): 56 fps, p95 5 ms; ended with the program's Stop |
| O1 | owner power cycle | goggles back as stock DJI |
| B2 | read after Remove + power cycle | no tinkerglass folders, nothing of ours |
| B3, B4, B5 | console PC screen, 60 s each | READY, 59.3 and 58.3 fps on the video plane; Integra untouched in B3 and B4 (it ran out of battery during B5) |
| B9 | window: Check, Try, PC screen Start | "Analog is not on these goggles now"; Try runs until power-off; PC screen refused with the power-cycle text |
| B10 | read during Try | Permissive, analog running, as designed |
| B13 | window: Stop analog | "Done: analog is off ..." with the SELinux note; nothing of ours left in memory |
| B15 | window closed while Try runs | the program exits; Try keeps running until power-off (1.7.1 design: Stop on close only while Try is still starting) |

## Run 2 (released installer, 7b7a30a, nobody at the goggles)

Every restart was the lead's controlled restart (`busybox reboot -f` over the service-mode adb) after the program's own
exit; the window was driven through its own page over its local debug port (127.0.0.1), not the mouse.

| Step | What | Result |
|---|---|---|
| C1z | PC screen Start after a Try that ended by a restart | refused "Analog FPV is installed, but this program cannot tell its state": empty analog folders stay after such a Try (Known problems) |
| C2 | window: Check, Clean up | "Files from an earlier analog run of this window are still on the goggles"; Clean up: "Done: analog is off"; then "Analog is not on these goggles now". Clean up with v0.5.2-alpha failed from inside the program; analog v0.5.3-alpha (channel serial 3) fixed it, passed twice |
| C3, C4 | read; console PC screen 60 s | nothing of Try left; READY, 57.3 and 59.5 fps on the video plane |
| C5, C6 | window: Check, Install (Keep) | "Installing, step 1 of 2"; "Installed: ANALOG v0.5.3-alpha ..."; loaded 3 of 3, start-up backup on the goggles and on the PC; `/vendor` ro |
| O3, D1, D4 | restart, read | ANALOG started at power-on (tgd), the install and the start line kept, `/vendor` ro, nothing of ours runs (twice) |
| D3 | window: Check, PC screen Start | "Installed: ANALOG v0.5.3-alpha ..."; PC screen refused with the Keep text, nothing sent |
| A3w | window: PC screen Start with the Permanent analog running | refused "Analog FPV is installed, but this program cannot tell its state" (defect G8-20 below); the B2b text is gone |
| A6, A7, A8 | console `--pause-analog` | refused with the same text, nothing written to the goggles; Permanent stays |
| A14, A15 | window: Check, Remove | "Removing, step 1 of 1"; "Removed: the goggles are back to stock, checked against the backup."; `/vendor/tinkerglass` gone, no start line |
| A16 | PC screen Start right after Remove | started (no analog in memory): "The goggles are showing your screen" |
| B1, B2 | window Check; read | "Analog is not on these goggles now"; no tinkerglass folders, SELinux Enforcing |
| B3, B4, B5 | console PC screen, 60 s each | READY, 55.5, 58.7 and 57.9 fps on the video plane |
| B9, B10, B13 | window: Check, Try, PC screen Start; Stop analog | running row; PC screen refused with the after-Try text; "Done: analog is off ..." |
| B15 | window closed while Try runs | the window closed; Try kept running until the restart (1.7.1 design) |

## Not run

- `N1`-`N4`, `B6`-`B8`: the plan runs `--capture native` on the installer, which has no `--capture` option (native
  sender is from source only). Nothing reached the goggles; plan error, not a program defect.
- `K1`-`K4` (Goggles 3 switched on by charging, `e3t`) and `D2a`/`D2b` (ANALOG in the goggles' own menu by eye) in
  run 2: they need hands at the goggles.
- `A17`, `A18`: no pause ran before Remove (G8-20), so there was nothing to read.
- `I1`-`I3` (Integra start beside a Goggles 3): the Integra's battery ran out in run 1.
- In run 2 the restart after Remove was refused by the goggles (`reboot: Operation not permitted`: no root adb after
  the program's own stop); B1-B8 of run 2 ran without it. Run 1 had the owner's power cycle there.

## Defects found

- B2b (run 1): `orchestrator/tg_coexist.py` `decide()` treated `init.svc.tinkerglass_boot = running` as "still
  starting", but the boot session keeps that service running for its whole life. Fixed in `33f7de2` (in the released
  installer); run 2 no longer shows the "still starting" text.
- G8-20 (run 2): `tg_status_ram()` reads `ram` with a `key=value` pattern, but `tgd status` prints JSON
  (`"ram": false`), so the state reads as unknown and `decide()` refuses with B3. Goggles with a Permanent analog are
  refused at Start and `--pause-analog` never runs. Safe (nothing is written to the goggles). Fix with tests on the
  real answer of the goggles on branch `fix/172-ram-json` (`ef25559`), for 1.7.2 with a live check of A3w and A6-A8.
- The B3 text after a Try ended by power-off says to switch the goggles off and on, which does not help: the way out
  is Check, then Clean up. Text for 1.7.2.

## Plan expectations corrected for 1.7.2

B14 (Permissive stays after Stop until power-off), B15 (no Stop on close after Try finished starting), A16 (Start is
allowed after Remove when no analog is in memory), A14 (v0.5.3-alpha says the goggles start as stock after Remove),
reads without root after a power cycle, `-refs 1` checked from the "Streaming with" line, "others untouched" when the
other goggles leave the bus by themselves, the analog version in the step texts (v0.5.3-alpha), and D3 pressing
Start only after Check has ended.
