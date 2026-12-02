# t2-s stage 3: live run on the Goggles 3 (2026-12-02, fw 01.00.1400)

Lock `C:/dev/.goggles-lock` taken 19:06:28 (lead chat 10 worker, t2-s stage 3). USB before the run:
`Goggles 3 (zv902) | Goggles3-753XN9N702FSPF | Port_#0004.Hub_#0001`, no Integra, no other DJI device.
No ShramkoGogglesLink process was running. Evidence: `C:/ShramkoU/Temp/goggles-video/t2/s3/{A,B}/`
(console, `run.log`, `eyepiece.log`, `watchdog.log`, `state-before.txt`, `state-after.txt`, `h7-*.txt`).
Tools (adapted copies): `C:/ShramkoU/Temp/goggles-video/t2/tools/` (`drive.py`, `state.sh`, `h7.sh`, `run.sh`).

## Goggles state

| | Before A (19:06:59) | After A (19:13:04) |
|---|---|---|
| ADB | already on (not power-cycled since earlier runs), `transport_id:1` | `transport_id:1` |
| `ro.product.device` / Android | `e3t_zv902` / 9 | same |
| `init.svc.adbd` / `init.svc.dji_glasses` | running / running | running / running |
| SELinux | Enforcing | Enforcing |
| watchdog state | `done` | `done` |
| `/vendor` | `ext4 (ro,seclabel,relatime)` | same |
| our processes | none (`bridge=` empty, dji_glasses 9175 stock) | none (`bridge=` empty, dji_glasses 32125, ppid 1, cgroup `/uid_0/pid_32125` = init's) |

`/proc/uptime` is `Permission denied` for the adb shell on this unit (not read).

## Run A (default options, 300 s, ffplay testsrc2 1080p60 on the desktop)

- Launcher from the worktree, `shramko_goggles_link.py` without options; driver stop by Ctrl+C at 300 s,
  exit rc 0 after 305 s. READY at about 26 s ("READY: the goggles are showing your screen").
- Service-mode requests in the PC log: 0 (ADB was already on: "Service mode is on" directly).
  `transport_id` 1 before, at 60 s, at 240 s and after: constant.
- Stream: `[goggles] stream: 1920x1080 H264 @100 fps`, `ddagrab + h264_nvenc`. Receiver fps from 55
  `[goggles] rx` lines: min 37.4, median 45.4, max 85.1 (the desktop test pattern is 60 fps; the late lines are
  about 81 fps). `dropped 99` is constant from the first line (start-up), no new drop afterwards.
- `dispout` (23 lines): last `pushed 13800, returned 13798, reclaimed (display drops) 0, errors 1`; the one error is
  the start-up `push_frame vop#0: -1001` (eyepiece.log line 20), as in 151714. Queue depth pushed - returned -
  reclaimed = 2 in every line.
- Exit: "the watchdog on the goggles stopped the receiver and set their own state back", "bridge stopped",
  SELinux read back enforcing, watchdog log `done: the goggles are back in their own state`.
- Issue #9 drop: did not show on this unit (ADB never left, transport id constant, no reconnect line).

## H7: do our processes die with adbd?

Reads at 60 s and 240 s (same pids both times). `/proc/<pid>/stat` fields pid, comm, state, ppid, pgrp, session,
then the `cpuacct` line of `/proc/<pid>/cgroup` (the `cpuset`, `memory`, `cpu` and v2 lines are `/` for all):

```
5009 (adbd) S 1 5009 0                         2:cpuacct:/uid_0/pid_5009
29285 (sh) S 1 29285 29285   watchdog sh       2:cpuacct:/uid_0/pid_5009
29434 (sh) S 1 29434 29434   inject.sh sh      2:cpuacct:/uid_0/pid_5009
29518 (dji_glasses) S 29434 29434 29434        2:cpuacct:/uid_0/pid_5009
29532 (eyepiece_bridge) S 1 29532 29532        2:cpuacct:/uid_0/pid_5009
29542 (eyepiece_bridge) S 29532 29532 29532    2:cpuacct:/uid_0/pid_5009
1 (init) S 0 0 0                               2:cpuacct:/
stock dji_glasses before the run: 9175 (dji_glasses) S 1 9175 0   2:cpuacct:/uid_0/pid_9175
```

Process group and session: no. Every one of ours is reparented to init (ppid 1) and leads its own session
(`setsid`: pgrp = session = own pid, or the inject shell's for our dji_glasses); none shares adbd's group
(5009) or session (0). Cgroup: yes. All five of ours sit in adbd's per-service cpuacct cgroup
`/uid_0/pid_5009`, which `setsid` does not change. On Android 9 init stops a service with
`killProcessGroup(uid, pid)` on `/acct/uid_<uid>/pid_<pid>`, which kills every process in that cgroup. So
when init stops adbd (leaving service mode / USB function change), the watchdog, the bridge, the inject
shell and our dji_glasses die with it: the dead-man watchdog cannot act in exactly the case it is for.
Plain answer: yes, by cgroup membership (not by process group or session). Not observed directly: we did not
make the goggles leave service mode; the kill is inferred from the cgroup and init's documented stop path
(consistent with U:131 + U:134 of the report). `cat /acct/uid_0/pid_5009/cgroup.procs` is `Permission
denied` for the shell, so the member list was read per process only.
