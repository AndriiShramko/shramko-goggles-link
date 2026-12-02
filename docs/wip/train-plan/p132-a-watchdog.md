# P132-A watchdog: the goggles' watchdog survives the goggles leaving service mode

Branch `train-132` (from `train-2` at `137b18e`, base of patch release 1.3.2). Read `00-common.md` sections
"Device-safety rules" and "Gates" first. Evidence: `docs/wip/t2-s-live.md` (H7 raw lines), `docs/wip/t2-s-report.md`
(finding 1, Q2, H7). Code read at `137b18e`.

## Goal

- Today: when the goggles leave service mode by themselves during a session (issue #9 shows it every ~20 s on one
  PC), the eyepiece goes black and stays black, and SELinux stays permissive, until the user powers the goggles off
  and on. The watchdog that should bring the stock view back dies together with adbd.
- After the fix: in the same case the watchdog lives on, sees the receiver gone and within a few seconds brings
  back the goggles' own view, `/vendor` read-only and SELinux enforcing, as after a normal stop. If the PC finds the
  goggles again, the next setup starts from that clean state. The picture drops themselves are not fixed here.

## Facts and inferences

- Known (live read, fw 01.00.1400, `t2-s-live.md` H7): watchdog `sh`, `inject.sh` `sh`, our `dji_glasses` and both
  `eyepiece_bridge` pids sit in `2:cpuacct:/uid_0/pid_<adbd>`; `cpuset`, `memory`, `cpu` and the v2 line are `/`;
  each has ppid 1 and its own session (`setsid`). `cat /acct/uid_0/pid_<adbd>/cgroup.procs` was "Permission
  denied" for the root shell while SELinux was permissive (so a DAC or other reason, not known which).
- Known (code): `start_watchdog` runs `setsid sh /data/local/tmp/natartos_watchdog.sh &` from `adb shell`; a child
  inherits its parent's cgroup, `setsid` does not change it.
- Inferred, not from the pinned trees (`_upstream/` has nothing on adbd stop or cgroups; `toolya/cli/src/usbmode.rs`
  only says `setup_usb.sh` owns `sys.usb.config`): AOSP 9 init stops a service with `KillProcessGroup`, which
  SIGKILLs every pid in `/acct/uid_<uid>/pid_<pid>`; leaving service mode most likely changes `sys.usb.config` to a
  set without adb, whose `init.usb.rc` trigger runs `stop adbd`. Issue #9 fits (second setup finds SELinux
  permissive, screen black, no DJI logo). The kill was never provoked by us.

## Options and decision

| | A: watchdog leaves the group itself (chosen) | B: PC moves it after start | C: parent outside adbd | D: PC repairs on reconnect only |
|---|---|---|---|---|
| How | at start writes `$$` into the root `cgroup.procs` of each hierarchy where it sits in `/uid_*` | `adb shell echo <pid> > /acct/cgroup.procs` | an init service or zygote app starts it | next deploy restores enforcing first |
| Writes on goggles | one pid into `/acct/cgroup.procs` (fw 1400) | same | init rc file (persists) or a foreign app | none new |
| Survives power-off | no (kernel attribute) | no | rc file would: forbidden | n/a |
| Weakness | write may be denied | same rights as A, one more step, a window before it runs | breaks rule 1, foreign code | user who unplugs stays black and permissive |

Decision: **A**. Same rights as B, but no window and no extra PC step; C breaks rule 1; D leaves the user stranded
in the exact case. D is partly there already (`_adopt_permissive`), nothing to add.

Details of A (stage 1): after the one-instance check and `echo $$ > $PIDF`, before `echo watching`:
- read the shell's own `$PROC/self/cgroup` (shell redirection, not `cat`); for each line `N:ctrls:path` with
  `path` starting `/uid_`, find the mount in `$PROC/mounts` of type `cgroup` (v1, option list contains every ctrl)
  or `cgroup2` (ctrls empty); target = `${WD_CGROOT}<mountpoint>/cgroup.procs`; `WD_CGROOT` is empty on goggles.
- write only if the mount point is absolute, has no space, and the target already exists as a regular file
  (never create a file); one `echo $$ >` per target, no retry, no other file.
- log one line per target: `cgroup: left <mountpoint>/<path>` or `cgroup: could not leave <mountpoint>/<path>
  (<reason>); if the goggles leave service mode, this watchdog ends with it`; nothing found: `cgroup: not in a
  service group`. Never exit, never change the rules: a failed write = today's behaviour plus that line.
- PC check (stage 2): after `watching`, read-only `p=$(cat <pid file>); cat /proc/$p/cgroup`; any `/uid_` path left
  -> one log line "the watchdog on the goggles may not outlive the USB service; if the goggles leave service mode
  by themselves, power them off and on to get their own view back" and `SESSION['wd_cgroup']='inside'`; else one
  quiet log line, `'outside'`; read error -> `'unknown'`, one log line. Never a refusal, never a second write.
- Which processes survive: **the watchdog alone**. The bridge must die (it holds the buttons with `-b`, has no PC
  after the drop, and its death is the trigger of the watchdog's "receiver ended" rule, which then acts within
  ~2 s); our `dji_glasses` dying is harmless (the watchdog runs `start dji_glasses`); `inject.sh` must not restart
  it. Moving more would widen the exception for nothing.

## Device-safety analysis

**Invariant: whenever no PC session is actively running a picture, exactly one watchdog of the latest session is
alive or has finished, and it is the only party that brings back the stock view, `/vendor` ro and enforcing; a
new setup never starts until that watchdog has reported `done` or `blocked` or was proven absent.**

**Exception for the lead to accept (rule 1).** The watchdog writes its own pid, once at start, into the root
`cgroup.procs` of a cgroup hierarchy it is in as `/uid_*`. On fw 01.00.1400 that is exactly
`/acct/cgroup.procs` (cpuacct v1). This is a process attribute held by the kernel in a pseudo-filesystem: nothing
is stored, it ends with the process and at power-off. No other cgroup path, no other pid, no file creation.
The adversary must check: the parser can never derive a target outside a `cgroup`/`cgroup2` mount; a missing or
odd `/proc/mounts` line writes nothing; the pid written is `$$` of the watchdog (not a child, not the PC shell);
the write cannot hit `/data` or `/vendor` by a crafted path; a v2 or other-firmware layout fails closed.

Harm review: (1) a surviving watchdog with no PC acts by its existing rules (receiver ended, no keep-alive 45 s,
grace 90 s); it cannot loop (acts once, exits). (2) It does not survive power-off (no boot hook; not in any rc).
(3) Root cpuacct group = accounting only, no limits: no CPU or memory effect.

Interplay with the PC loop of issue #9 (drop, re-enable service mode, setup again every ~20 s):
- After the drop the bridge is gone (cgroup kill), so the watchdog acts within ~2 s: kill leftovers, `start
  dji_glasses`, `/vendor` ro, one SELinux byte only if the 4 bytes read permissive. The PC needs several 0x64
  sends plus adb attach before deploy, so the watchdog usually finishes first.
- If the PC is faster: `deploy` calls `take_guard` before anything else (before `/vendor` rw and the SELinux step):
  `stop_by_watchdog` sees `acting` and waits for `done`/`blocked`, or `watching` and asks it to stop; `WD_STOP`
  waits up to 30 s while `acting`. So the old watchdog can never undo a fresh setup or leave `/vendor` rw behind a
  new push: the new session opens `/vendor` only after it. The marker is the state file plus the pid file (an old
  watchdog exits without acting once the pid file is not its own).
- The restore file is per watchdog (removed after one use; `write_restore` writes the new one only in
  `start_watchdog`, after the old one ended). A stale `SESSION['selinux_wrote']` in the same launcher process can
  give the new watchdog a restore file while SELinux is enforcing: its 4-byte check then writes nothing. Adversary
  confirms this with a harness case.
- New risk to check: the PC's keep-alive touches reach the old watchdog after re-attach; they do not stop the
  "receiver ended" rule (it acts even with keep-alives).
- A drop during deploy before the new bridge starts: the new watchdog (now surviving) acts by grace/keep-alive;
  the next deploy stops it through `take_guard` first.

## Stages

| # | Stage | Kind | Model | Files | Ready (no goggles) |
|---|---|---|---|---|---|
| 1 | Watchdog leaves the service group | think | opus | `goggles-mods/dist/natartos_watchdog.sh`, `goggles-mods/dist/SHA256SUMS.txt`, `tests/watchdog_harness.py` (fixtures `proc/self/cgroup`, `proc/mounts`, `WD_CGROOT`), new `tests/test_watchdog_cgroup.py` | cases: (a) fw-1400 layout -> `cgroup.procs` under the fake `/acct` holds the pid from the pid file, log `cgroup: left`, state `watching`; (b) target is a directory (write fails) -> `could not leave` line, still `watching`, later acts as before; (c) all lines `/` -> `not in a service group`, no write; (d) mount line of type `ext4` or a path with a space, or target missing -> no write, no file created; (e) bridge gone after the move -> `acting: the receiver ended`, `done`; (f) stale restore file, memory enforcing -> nothing written. Existing `test_watchdog_sh.py`, `test_blind_stop.py`, `test_g8r4_review.py` still pass |
| 2 | PC reads the watchdog's group after start | by spec | opus | `orchestrator/deploy_goggles3.py` (`watchdog_cgroup(adb)`, call in `start_watchdog`, `SESSION['wd_cgroup']`), `tests/fake_adb.py` (answer for `/proc/<pid>/cgroup`, default outside), new `tests/test_watchdog_cgroup_pc.py`, pinned command lists in `tests/test_deploy_guard.py` if they change | outside -> one quiet line, `'outside'`; `/uid_0/pid_5009` line -> the warning line once, deploy goes on; adb timeout -> `'unknown'`, deploy goes on; command is read-only (no `>`, no `echo` into `/acct`) |
| 3 | Docs | by spec | sonnet | `docs/warnings.md` ("What the program does on the goggles"), `SECURITY.md`, `docs/agent-map.md` (one line: cgroup move, `SESSION['wd_cgroup']`), `docs/STATUS.md` | reviewer checks each sentence against code; G6 sign-off for `docs/agent-map.md` |
| 4 | Release 1.3.2 text and version | by spec | lead | `shramko_goggles_link.py` `__version__`, `docs/releases/1.3.2.md` | after review SHIP and G8 |

Ownership: the watchdog script, its `SHA256SUMS.txt` line and the harness belong to stage 1 only; the start
command and `start_watchdog` (unchanged command, new read after it) and `fake_adb.py` additions to stage 2; docs to
stage 3; version and release notes to the lead. Nobody else edits these files on `train-132`.

## Negative controls

- Stage 1: `python -X utf8 "$HOME/.claude/skills/limit-safe-work/scripts/neg_control.py" --repo C:/dev/ggl-wt/p132
  --ref 137b18e --files goggles-mods/dist/natartos_watchdog.sh goggles-mods/dist/SHA256SUMS.txt --
  python -X utf8 -m pytest -q tests/test_watchdog_cgroup.py -k "layout or fails"` -> `NEG OK`. Cases (c), (d), (f)
  are must-not-write guards that pass on the base too: say so in Status, no NEG for them.
- Stage 2: `--files orchestrator/deploy_goggles3.py -- python -X utf8 -m pytest -q tests/test_watchdog_cgroup_pc.py`
  -> `NEG OK` (fails on the missing function and line).

## Live items for the lead's G8 (fw 01.00.1400, under the lock, normal launcher path)

1. Read-only before the run: `id -Z`, `grep Cap /proc/self/status`, `ls -lZ /acct/cgroup.procs`, `grep cgroup
   /proc/mounts`. Explains a failed write if item 2 fails.
2. After READY: `cat /proc/$(cat /data/local/tmp/natartos_watchdog.pid)/cgroup` has no `/uid_` path; watchdog log has
   `cgroup: left /acct/uid_0/pid_<adbd>`; `run.log` has the quiet line, `SESSION['wd_cgroup']='outside'`.
3. Normal start and Ctrl+C stop unchanged: `done`, stock `dji_glasses`, `/vendor` ro, enforcing (as run A).
4. Cable pull as in train 1: the watchdog acts by its rule, `done`, stock view seen by a person.
5. Bridge and our `dji_glasses` still in adbd's group (only the watchdog moved).
6. Cannot be provoked by us: the goggles leaving service mode (no USB mode change allowed). Who: the user of
   issue #9 (fw 01.00.1600). Ask him to run 1.3.2 once as before and, after the first drop, say: does the DJI view
   come back by itself within a few seconds without power-off (yes/no), and send the log; in the log we look for the
   second setup's `[1/6]` line writing SELinux (not adopting permissive) and the line "had already set their own
   state back". If his adb still works after a drop, the content of `/data/local/tmp/natartos_watchdog.log`.

## Contents of release 1.3.2

- This lane (stages 1-3).
- From lane t2-s, reviewed (SHIP at `4461127`), already on this branch: adb error text is never shown as a model
  name; an earlier receiver must be gone before `/vendor` is opened (stage 2b); the measurement switch
  `SHRAMKO_RX_METRICS=1` (stage 2c, not a user option).
- Release notes, this fix: "If the goggles leave service mode by themselves while the picture runs, their safety
  watchdog now keeps running and brings back their own view and settings, as after a normal stop. This does not
  yet explain why some setups lose the connection every few seconds; that is still being looked into."

## What the adversary reviewer should attack

- The cgroup parser: can any `/proc/mounts` or `/proc/self/cgroup` content lead to a write outside the root
  `cgroup.procs` of a cgroup mount, to file creation, or to a write of another pid?
- `$PROC/self/cgroup` read by redirection gives the shell's own group; `cat` would give cat's (same, but prove it).
- Does the move happen before `watching`, so the PC's read is never too early?
- Order in `deploy` and `uninstall`: `take_guard` before `/vendor` rw and the SELinux step on every path,
  including the reconnect loop in `stream_rounds`; can an old surviving watchdog act after a new one started?
- `WD_STOP` still finds the moved watchdog (cmdline match, cgroup-independent).
- The warning line: calm, true, no promise; shown once per session, not per reconnect round.
- Is surviving adbd's stop ever harmful (e.g. `adb root` restarts adbd mid-session: the old watchdog now lives on
  and acts on its rules; is that correct?).

## Not verified

- That init kills adbd's group when the goggles leave service mode (inferred from AOSP 9, not from pinned sources,
  not provoked).
- That the root shell may write `/acct/cgroup.procs` (the read of adbd's `cgroup.procs` was denied; reason unknown).
- Layout on fw 01.00.1600 (cgroup v1 `/acct` assumed; v2 handled by the parser only on paper).
- That the fix changes anything for issue #9: only the user can confirm.

## Status

- [ ] 1. watchdog leaves the service group + harness cases, SHA256SUMS, NEG
- [ ] 2. PC read of the watchdog's group + tests, NEG
- [ ] 3. docs
- [ ] lead accepts the rule-1 exception (`/acct/cgroup.procs`, own pid, once)
- [ ] review (normal + adversary) SHIP
- [ ] G8 items 1-5 (lead); item 6 asked in issue #9
- [ ] 4. version 1.3.2 and release notes (lead)

## Cost notes

- Planning (p132-a): ~14 replies; most went to reading the 300-line watchdog script and the start/guard code in
  slices; cheaper: an agent-map line naming `take_guard` order and the harness fixture layout.
