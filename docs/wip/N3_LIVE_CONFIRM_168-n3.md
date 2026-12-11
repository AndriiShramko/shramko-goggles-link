# N3 live-confirmation checklist — after the receiver separation (lane 168 / wip/168-n3)

For an **N3 tester with real DJI Goggles N3 (`zv300`) on firmware `01.00.09.00`** (the only firmware the N3
live path is confirmed on). This checks that moving the N3 bridge into `goggles-mods/dist-n3/` did not break
the N3 picture, and that the stock screen always comes back. **No goggles exist on the dev PC or the laptop
(Andrei, 09.12.2026: "N3 нет на руках"), so this cannot be run here** — it is written for whoever has an N3
(a community tester, e.g. the people on issue #113 / #7). Routing is the lead's call; see
[168-n3.md](168-n3.md) task 5.

## Safety (same as every N3 run)
- Everything is behind `--experimental-n3-stream` (off by default). Nothing is written to `/system`.
- A power cycle of the goggles always returns them to the stock DJI screen. If a step does not restore the
  screen, power-cycle and report that — do not keep trying.
- Stop at any DJI warning or checkpoint.

## Preconditions
- Real DJI Goggles N3 `zv300`, firmware `01.00.09.00`, stock.
- **DJI Assistant 2 fully closed** — window *and* its background service (it holds USB interface 4).
- Run the program **as Administrator**.
- Fresh power-on of the goggles right before the run.
- Build under test: a `wip/168-n3` build (installer or `python shramko_goggles_link.py`), i.e. after commit
  `N3: move the live-video 0002 patch off the shared Goggles 3 receiver`. The N3 bridge must be the one in
  `goggles-mods/dist-n3/eyepiece_bridge`, SHA-256 `b298f831cd203aa6daa395a63eaf4b6a45602c54f0b00b8322e5a6f2299550cc`.

## Steps

1. **Separation sanity (on the PC, before touching goggles).**
   - `sha256sum goggles-mods/dist/eyepiece_bridge` → must be `e7bae1f726a9b5140e99f090fd8fd314b296929f9aafa56eeb7bb62ee9aebc43` (the clean v1.6.7 bridge).
   - `sha256sum goggles-mods/dist-n3/eyepiece_bridge` → must be `b298f831…`.

2. **N3 live video.** Run `--experimental-n3-stream`. Expected: the PC screen appears on the N3 OLED
   (`swdec → ION NV12 → VIDEO0`), low latency (~12 ms as before). **This is the key check: the N3 picture
   must still work after the bridge moved to `dist-n3/`.**
   - On the goggles, confirm the pushed binary is the N3 build:
     `adb shell sha256sum /data/local/tmp/eyepiece_bridge` → `b298f831…`.

3. **Stop with Ctrl+C.** The bridge stops and the **stock DJI screen comes back**. Confirm
   `getprop init.svc.dji_glasses` reports `running`.

4. **Stop with `--experimental-n3-stream --stop`.** Again the stock screen returns; same `getprop` check.

5. **Close the program window mid-stream** (not Ctrl+C). The dead-man must restore the stock screen within
   a few seconds.

6. **Power-cycle** the goggles and confirm they boot to the normal DJI screen; `/vendor` read-only, none of
   our processes running, `/system` untouched.

7. **(Optional, if the tester also has a regular Goggles 3)** A normal Goggles 3 install + stream + stop
   still works and the goggles read stock after — confirms the `dist/` restore to v1.6.7 changed nothing
   for Goggles 3 users.

## What to return
- The full console log of each run.
- Whether live video showed on the N3 in step 2 (yes/no), and the felt latency.
- The `getprop init.svc.dji_glasses` output after steps 3, 4, 5.
- The `sha256sum /data/local/tmp/eyepiece_bridge` from step 2 (expect `b298f831…`).
- Whether the stock screen returned after every stop, and after the power cycle.
- `RESULT: PASS | FAIL | BLOCKED — <one line>`.

A **PASS** here (plus the laptop/CI byte proof C in `N3_RECEIVER_SEPARATION_PROOF.md`) is what the lead
needs before the separation goes to main.
