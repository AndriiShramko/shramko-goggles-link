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
- [ ] 5. Live smoke from source: close window, forced kill, Ctrl+C
- [ ] 6. SECURITY.md, docs/FAQ.md, docs/warnings.md, orchestrator/notices.py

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
