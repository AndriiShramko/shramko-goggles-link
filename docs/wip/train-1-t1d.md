# Lane t1-d: goggles return to stock when the PC goes away (dead-man watchdog)

Branch `t1-d-deadman` from `train-1` (`569231d`), worktree `C:/dev/ggl-wt/t1-d`. Blocker of 1.3.0: closing the
program window during a stream left the goggles frozen (user report 01.12 ~19:30).
Evidence folder: `U:/Temp/goggles-video/train-1/t1d/` (`state.log`, camera frames `*.png`, clips `clips/`).
Live helper (not in git): scratchpad `live.py` (read-only state lines, camera crop, start/close/Ctrl+C/kill of our own run).

## Status

- [x] 1. Baseline on built 1.3.0 (exe `ShramkoGogglesLink-Setup-1.3.0.exe`), 01.12 22:04-22:10
- [x] 2. PC side: `orchestrator/deadman.py` (console close / logoff / shutdown / break handler, SIGBREAK / SIGTERM / SIGHUP), wired in `shramko_goggles_link.main()`
- [x] 3. Goggles side: `goggles-mods/dist/natartos_watchdog.sh` (in SHA256SUMS), deploy stops the old one first and starts it last, stop_receiver and --uninstall end it, its files in `OUR_TMP_FILES`
- [x] 4. Tests: `tests/test_deadman.py` (18), `tests/test_watchdog_sh.py` (15, harness `tests/watchdog_harness.py`); scene `window_closed` in `scripts/simulate_waiting.py` (PASS). Whole `tests/`: 218 passed; ruff: all checks passed; G3 rc 0. Negative controls (neg_control.py, ref train-1): test_deadman with old deploy + no deadman NEG OK; with only old deploy NEG OK (14 failed); watchdog tests with no script NEG OK; launcher wiring NEG OK
- [x] 5. Live smoke from source (`python shramko_goggles_link.py` of this worktree in its own conhost window), 01.12 22:26-22:30: PASS
- [x] 6. SECURITY.md (rows + section "When the window is closed or the PC goes away"), docs/FAQ.md, docs/warnings.md, orchestrator/notices.py (FIRST_RUN); older-version advice included. test_notices 13 passed, scan_injection 0 hard

- [x] 7. Adversary review fixes (01.12 evening): clean stop through the watchdog, watchdog before the SELinux step,
  uninstall ends the old watchdog first, PC keep-alive. Tests: whole `tests/` 236 passed, ruff clean, G3 rc 0
  (window_closed PASS). NEG OK: old deploy_goggles3 -> 11 of 11 new close/uninstall/stop tests fail; old watchdog
  script -> 3 of 3 keep-alive tests fail
- [ ] 8. Live smoke from source after the fixes (close -> stock by itself; start again; Ctrl+C)

## Adversary review (01.12), what was done

| # | Finding | Verdict | Fix |
|---|---|---|---|
| 1 blocker | clean stop killed the watchdog first and cleared `receiver_started` | real | `stop_receiver`: `stop_by_watchdog` (stop request, wait up to 30 s for `done`), then the PC checks each part (read-before-write finds enforcing, writes nothing) and `WD_STOP` last; if no watchdog or it does not finish, `WD_STOP` first (one SELinux writer). `receiver_started` False only after the stop |
| 2 major | deploy unguarded from the SELinux write to `start_watchdog` | real | watchdog started right after `stop_watchdog`, before `[1/6]`; restore file written the moment the restore is owed (`_ON_OWED` hook in `selinux_permissive`, again after it); `deadman.session_active` = `receiver_started or selinux_wrote`; a deploy failure before the inject now also goes through `stop_receiver` |
| 3 minor | `--uninstall` wrote SELinux while an old watchdog could act | real | `stop_watchdog` after `vendor_gate`, before `selinux_permissive` |
| 4 minor | pause with no pause frame -> 60 s stall cut | real | PC keep-alive: `deadman.KeepAlive` touches `natartos_watchdog.alive` every 5 s while the session is active (only when the watchdog's pid file exists); each touch resets the watchdog's idle and stall counters; comment fixed |
| 5 minor | encoder probes without a client > 20 s / several > 90 s | real | same keep-alive (idle counter covers no-client and first-client grace) |
| 6 minor (t1-e) | `--goggles` silently ignored without a PnP list | see `train-1-t1e.md` | |

## Design

- PC (`orchestrator/deadman.py`): SetConsoleCtrlHandler for CLOSE/LOGOFF/SHUTDOWN/BREAK, signal handlers for
  SIGBREAK/SIGTERM/SIGHUP. If a receiver of this session runs: one command `touch /data/local/tmp/natartos_watchdog.stop`
  (adb timeout 2.5 s, in a thread), then `os._exit(130)` within 3 s. Ctrl+C keeps the clean stop.
- Goggles (`natartos_watchdog.sh`, run detached with setsid from `/vendor/natartos/`): polls every 1 s.
  Client = ESTABLISHED line on local `:A5B4` in `/proc/net/tcp` (adbd holds it for `adb forward`); frames flowing =
  client present and bridge `rchar` grew. Acts on: stop request (when frames do not flow), no client for 20 s after
  one was seen, no first client in 90 s, client connected but nothing read for 60 s (PC asleep; a paused stream still
  sends 1 frame/s). Act = pkill bridge, kill inject loop + injected dji_glasses, `start dji_glasses`, wait for stock,
  remount /vendor ro + check, SELinux from `natartos_watchdog.restore` (`ADDR ADDR+1 0x01000000`, written by deploy
  only when the session owes the restore; deleted before use): read 32 bits, write 1 byte only on exact
  `0x01000000`, read back, never twice. Then exits. Single instance via pid file + cmdline check.
- Deploy: `stop_watchdog` right after the gates (waits up to 30 s if the old one is acting), `start_watchdog` after
  the forward (console warning if it does not report `watching`). `stop_receiver` and `--uninstall` end it first.

## 5. Live smoke (fix, from source)

| Case | What happened | State after (read-only) | Camera |
|---|---|---|---|
| A: window closed (WM_CLOSE) | picture after 18 s; program gone 1.3 s after close; its log: "the window was closed: asked the goggles to return to their own state now", "exit after 0.1 s"; watchdog log 22:27:07 "acting: the PC asked to stop", done 22:27:10 | +10 s and +30 s: Enforcing, svc running, stock dji_glasses, no bridge, /vendor ro, wd_state done | +30 s stock DJI cyan screen (`A-close+30s.png`) |
| B: start again, then taskkill /F | picture came back after 16 s (`B-streaming.png`: desktop); killed ~22:28:2x; +10 s still ours (inside the 20 s); watchdog 22:28:48 "acting: no PC client for 20 s", done 22:28:51 | +35 s: Enforcing, stock dji_glasses, no bridge, /vendor ro | +35 s stock DJI screen (`B-kill+35s.png`) |
| C: start again, Ctrl+C | picture after 16 s; program gone 5 s after Ctrl+C | +15 s: Enforcing, svc running, stock dji_glasses, no bridge, /vendor ro; no watchdog process (`pidof sh` list), only `natartos_watchdog.log` left in /data/local/tmp | not usable: the camera framing changed at ~22:30 (eyepiece no longer in the run-08 region, `C-ctrlc+15s.png`) |

End state: the normal after-quit state (receiver files installed, enforcing, stock UI, /vendor ro, no watchdog).
Lock `C:/dev/.goggles-lock` taken 22:02, removed 22:31. `usb_away.sh`/`usb_away.log` in /data/local/tmp are not ours
(29.11, another lane); left alone.

## Not verified

- Windows log-off and shutdown events (not triggered live; per the Windows docs a console process that loaded
  user32 does not get them, then the 20 s watchdog covers it).
- PC sleep and a pulled cable live (the stall and no-client rules are tested in the shell harness only).
- The onefile build (`deadman` added to the spec hiddenimports; not built in this lane). The 1.3.0 exe's
  bootloader also receives the close event; behaviour of the bootloader + child pair on close not checked.
- The macOS launcher `mac/goggles_link_mac.py` still deploys its own way (no watchdog, no handler).
- The power-on problem the user reported: not reproduced, cause unknown.

## 1. Baseline (1.3.0 as built)

Found at 22:02, before anything of this lane ran: the goggles were already in the "PC went away" state from an
earlier run that was not this lane's (no ShramkoGogglesLink process on the PC; bridge log `client disconnected`
about 13 min earlier): Permissive, `eyepiece_bridge` listening with no client, injected `dji_glasses`, inject
loop running, `/vendor` ro. Camera: a frozen desktop frame in the eyepiece (`pre-baseline.png`).

Run (log `run-20261201-220436.log`): the 1.3.0 exe adopted the permissive state (D3 path), picture after 24 s,
`clients=1`. Window closed with WM_CLOSE (the X button): the program was gone in 2.0 s, its log has no stop line.

| Time | getenforce | bridge | dji_glasses | inject loop | /vendor | client | camera (eyepiece) |
|---|---|---|---|---|---|---|---|
| +10 s | Permissive | running (2 pids) | ours (injected) | running | ro | 0 | frozen desktop frame, monitor shows other content (`baseline-close+10s.png`) |
| +60 s | Permissive | running | ours | running | ro | 0 | same frozen frame, identical to +10 s (`baseline-close+60s.png`) |

So on 1.3.0 the goggles stay in the injected, permissive, frozen state until power-off. `/vendor` stays ro
(deploy remounts it ro before the inject), so the open items after a close are SELinux, the receiver and the frozen UI.

Recovery: 1.3.0 started again, picture after 20 s, Ctrl+C: program gone after 5 s; at +20 s stock state:
`getenforce` = "Permission denied" (the shell cannot read it under enforcing; under permissive it prints
Permissive), `init.svc.dji_glasses` running, stock `dji_glasses`, no bridge, `/vendor` ro. Camera: the stock DJI
screen, a bright cyan field (`baseline-recovered2.png`).

Note for live work from Git Bash: a program started from it inherits "ignore Ctrl+C"; `live.py start` clears it
first (`SetConsoleCtrlHandler(NULL, FALSE)`), otherwise Ctrl+C never reaches the program.

Facts seen on the goggles (read-only) for the design: `/proc/net/tcp` exists (no `tcp6`); the bridge listens on
`0100007F:A5B4` (st `0A`), a PC client shows as st `01` on the same local address; `/proc/<bridge>/io` is
readable (`rchar` grows while frames arrive); the bridge logs `client disconnected` and `rx .. fps` lines.

## Cost notes

- t1-d (01.12, ~50 turns): most went to the live helper (start in a closable conhost, WM_CLOSE, Ctrl+C injection: Git Bash
  passes "ignore Ctrl+C" to children, one wasted run) and to the shell harness. Cheaper: a committed `tools/live/`
  helper with state/cam/start/close/ctrlc/kill, and a note in ENV.md about the inherited Ctrl+C flag.
- adversary review t1-d + t1-e (01.12, ~20 turns): most went to tracing the PC stream loop (eyepiece_pc) for gaps
  longer than the watchdog timeouts. Cheaper: a short note in the status file on which PC paths hold or drop the
  client connection and for how long. Adversary tests: C:/dev/ggl-wt/review/test_t1d_adversary.py (3 FAIL = open).
