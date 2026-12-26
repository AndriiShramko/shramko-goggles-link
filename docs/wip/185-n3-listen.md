# 185-n3-listen: bind the N3 experimental root shell to the USB link

Branch `lane/185-n3-listen` from 443cdcf6. DO NOT PUSH; the lead ships it with the release.
No issue, no PR. Commit messages stay neutral and short.

## Status: DONE (local branch committed, tests green). Not verified on N3 hardware.

## What changed

- [x] `orchestrator/duml.py`: the N3 listener command now binds nc to the USB-link address.
  - `N3_SHELL_CMD` (default) = `nc -l -p 4444 -s 192.168.60.2 -e /system/bin/sh` inside the respawn loop.
    `-s` is placed after `-l -p` so the literal `nc -l` is kept (the `--stop` pkill pattern still matches).
  - `N3_SHELL_CMD_ANY` (new) = today's unbound command (`nc -l -p 4444 ...`), fallback only.
  - Both share `_SHELL_LOOP`, which now has `sleep 1` in the `while true` loop so an nc that exits at
    once (e.g. a build that rejects `-s`) does not spin the goggles CPU at full speed.
  - Lengths (printed by the self-check): bound 201 B, unbound 185 B, stop 24 B -> all <= 255.
- [x] `orchestrator/n3_adb.py`:
  - new `fall_back_to_unbound(link, ...)`: sends `N3_STOP_CMD`, then `N3_SHELL_CMD_ANY`, prints one
    plain `[n3] NOTE: ...` line (open on every network, no password, until `--stop`/power-off), then
    waits once more. Never silent.
  - `_after_spawn` now takes `link` and, when the bound listener does not answer within the existing
    wait (`wait_for_shell`, `REACH_S` = 20 s) AND the host adapter is fine (ensure_host_ip not
    NOTFOUND/ERROR/INACTIVE), calls the fallback before giving up. `activate` passes `link` through.
  - On any give-up (code != 0) `activate`'s finally still runs `close_spawned_listener` (one
    `N3_STOP_CMD`), which closes whichever variant is running, so nothing is left behind.
- [x] Docs corrected to what is true after the change (plain):
  - `docs/warnings.md:71`, `docs/n3-activation-test.md:18-19` and `:87-88`.
  - `docs/releases/1.8.5.md`: one neutral bullet added under "What is fixed".
  - `SECURITY.md`: does NOT mention N3 (grep found nothing), so it was not touched.
  - The launcher shows no runtime "cable only / any program on this PC" consent text to correct; the
    only such claim was in the two docs above. The fallback NOTE line is the runtime statement.
- [x] `tests/test_n3_adb.py`: SHELL_HEX re-pinned (bound), ANY_HEX added; new tests for bind, stop
  pattern covering both, sleep, length, bound-sent-first, and the three fallback cases. 50 tests pass
  (`tests/test_n3_adb.py` 44 + `tests/test_duml.py` 6).

## The other N3 listeners (report for the lead; NOT changed here)

- **TCP 5572 (video receiver, `orchestrator/n3_video0.py`).** The goggles-side receiver `n3_video0_rx`
  is launched with `--port 5572` only; the launch command passes NO bind address, and the receiver is
  a prebuilt OpenN3Display binary (`goggles-mods/dist-n3-video0/n3_video0_rx`) whose source is not in
  this repo. `docs/research/n3/N3_ROOT_RISKS.md:85` states it "binds port 5572 on all IPv4 interfaces
  and accepts a client without authentication." So 5572 is UNBOUND (all interfaces). It carries video
  frames only, no shell; still an open unauthenticated listener. A fix would need either a `--host`/
  bind arg supported by that binary (unknown) or the same bound/unbound fallback. Lead to decide.
- **TCP 5555 (root adb, `orchestrator/n3_onebutton.py`, `--experimental-n3-analog` only).** Turned on
  with `setprop service.adb.tcp.port 5555` + adbd restart (`ADB_TCP_ON`). Stock Android adbd in TCP
  mode binds to ALL interfaces; there is no per-interface bind property, so this is UNBOUND and gives
  root (service.adb.root 1) with no auth. It is only up during an analog Try, is torn down and the old
  adb props restored at every end (incl. Ctrl+C / dead man), and a power-cycle ends it. Same exposure
  class as the nc shell while it is up. Lead to decide whether to flag/limit it.

## Not verified on hardware (we have no N3; cannot test)

- That busybox/toybox `nc` on real N3 firmware accepts `-s ADDR` and binds the LISTEN socket to it.
  No busybox/toybox source or man page is present in this repo to check against (searched); the `-s`
  = local source address option is documented for both busybox and toybox nc, but this is from general
  knowledge, not a local source. The fallback is the safety net: if `-s` errors, the port never
  answers, and the program switches to the announced unbound listener, so the route keeps working.
- Residual risk if `-s` is ACCEPTED but IGNORED by some nc build: the port would answer on
  192.168.60.2 (so no fallback), yet the socket could still be on all interfaces. Not detectable from
  the PC without a second interface on the goggles. An N3 owner would have to confirm this.

## What an N3 owner would have to check

1. Run `--experimental-n3-adb` and confirm the console does NOT print the `[n3] NOTE: ... every
   network ...` line (i.e. the bound command worked and the fallback did not fire).
2. On the goggles shell (or via adb once up), run `netstat -tln` (or `busybox netstat`) and confirm
   `:4444` is bound to `192.168.60.2:4444`, not `0.0.0.0:4444`.
3. If Wi-Fi/another network is up on the goggles in that mode, confirm port 4444 is NOT reachable from
   a device on that other network.
4. Confirm `--stop` ends the listener whichever variant ran (`pkill -f 'nc -l'`).

## Cost notes

- Most turns: the opening batch (map read + duml.py/n3_adb.py slices + full test file) and locating all
  three listeners + the exact doc claim lines. Cheaper next time: `docs/agent-map.md` already points to
  `n3_adb.py`/`n3_video0.py`/`n3_onebutton.py`; reading those three plus `duml.py` N3 block in the first
  batch (done) was the right move. The hex re-pin needed one `python duml.py` run to print the bytes.
