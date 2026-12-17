# 1.7.1: the PC screen on goggles with the analog Permanent mode (coexist design)

Status: design rev 4 (rev 3 plus the goggles-safety adversary round 2: 8 findings, all applied, section "Adversary
round 2"), 13.12.2026, read-only work (no adb, no goggles, nothing built or run). English. Owner: lane `171-analog`; code in lane `171-coexist` (section 7).
Cites: `tg:` = `C:/dev/ggl-wt/_ref/tinkerglass-f5042f0/` (f5042f0; `session.c`, `tgd.c`, `tgd.h` under
`device/runtime/tgd/`; `entry.c`, `view/*.c` under `mods/analog/`), `pkg:` = the final analog v0.5.1-alpha package
(zip sha256 570d9d16..., read as text; `analog_cli.py`, `menu/orchestrator/analog_menu.py`), `pkg206:` = the earlier
206c6383 build (not rechecked), `dg3` = `orchestrator/deploy_goggles3.py`, `wd` = `goggles-mods/dist/natartos_watchdog.sh`,
`sgl` = `shramko_goggles_link.py`, `rig:` = `C:/dev/ggl-wt/lead-tools/rig/kit/`, `A1`-`A9` = the analog lead's answers
(section 6; from tinkerglass code, nothing verified on goggles unless said).
Measured 13.12 (fw 01.00.1600/38460, Permanent, usb-off, bus REV_0504): after power-on Permissive, /vendor ro, nothing of
ours, tgd boot session running, `run/analog/status` tone=grey value=Off with O4 chosen, no `analog_view`. No 1.7.0 run
was made on these goggles (the rig refused it, `rig:run_live.py:790-792`), so section 1 is by code only.

## 1. What 1.7.0 does on these goggles, and what tgd does at each step

| # | 1.7.0 | tgd / tinkerglass at that moment |
|---|---|---|
| 1 | Guard: REV_0504 is not `REV_0540` and no interface under tinkerglass' GUID (usb-off), so `present()` is False (`orchestrator/tinkerglass_guard.py:28-29,140-147`) and `reach_service_mode` sends DUML and raises adb (`sgl:1462-1500`). | Nothing: its USB mode is off; `tg-usbd` outlives sessions (`session.c:294`). |
| 2 | Read-only gates (`dg3:1187-1190`, `956-976`). | Nothing. |
| 3 | `take_guard`: ends an old watchdog, `tmp_probe` sees `Permissive` and calls the folder "refused" (`dg3:1828-1832`), so the closed order `selinux_first` (`dg3:1743-1746`). | Nothing. |
| 4 | `permissive_first` -> `selinux_permissive` finds permissive (`dg3:782-789`) -> `_adopt_permissive` (`dg3:700-717`): 1600 is not in `KNOWN_BUILDS` (`dg3:44`), so a structural search for one match (`dg3:684-695`). One match: `selinux_wrote=True` and the false line "an earlier run did not finish ... set back to enforcing when this run ends" (`dg3:711-712`), `_owed()` gives the watchdog a restore file. Else `unrestorable` (`dg3:714`), and every exit prints RECOVERY claiming "permissive when this run began" (`dg3:1539-1541`, `751`). Which branch 1600 takes: not known. | tgd made it permissive at boot, after its gates (`session.c:663-672`, `tg:.../selinux.c:18-50`); it never checks or restores it again (A4, A5). |
| 5 | `ui_state` (`dg3:1207`): tgd's modded `dji_glasses` maps `/vendor/tinkerglass`, not `natartos`, so `UI_STATE` counts it as `stock` (`dg3:1379-1382`); no "earlier receiver" branch. | Its UI is a child of tgd, `init.svc.dji_glasses` is `stopped` (`session.c:388`, `tg:docs/architecture.md:92,98`). |
| 6 | `/vendor` rw, push `/vendor/natartos`, ro (`dg3:1215-1237`). | Holds its index open read-only (`session.c:492-494`); its admission flock was released (`session.c:657`). A ro remount beside its read-only mapped files: expected fine, not verified. |
| 7 | `inject.sh`: sleep 3, `stop dji_glasses` (no-op), `kill $(pidof dji_glasses)` = SIGTERM to **tgd's UI**, sleep 1, own loop starts `/system/bin/dji_glasses -g -f` with our `LD_PRELOAD` (`goggles-mods/dist/inject.sh:27-34,48-56`). | `waitpid` sees its UI die (`session.c:826-827`), `stop_apps` (`:830`; SIGTERM to `analog_view`, radio back by `radio_stock`, A8), `record_crash("killed by signal 15")` (`:836`, `:200-208`), sleeps 2 s and **respawns its modded UI** (`:848-855`). |
| 8 | Loader poll finds our loader in an environ (`dg3:1262-1269`), bridge starts. | Two `dji_glasses` run: ours and tgd's (`session.c:409`, `inject.sh:54`). tgd never looks at other UIs while it supervises (`kill_leftover_ui` only at a session start, `session.c:328-344,395`). What two UIs do to planes, buttons, DUML: not known. |
| 9 | (during the run) | tgd's UI healthy at 35 s: session goes on beside ours. Not healthy, or 3 deaths in 120 s: `restore_stock` = init `start dji_glasses` (a third UI), session ends (`session.c:841-847,857-890`; `tg:device/sdk/tg_contract.h:134-140`). |
| 10 | Stop (`dg3:2105-2145`, `_closed_stop` `1942-1966`): kill our loop and UI, then `start dji_glasses` (`dg3:1505-1506`, `wd:140`). `_stock_ok` passes on tgd's modded UI counted as stock (`dg3:1405-1406`, `wd:106-110`). Adopted case: the watchdog writes **enforcing** (`wd:164-193`). Unrestorable case: `_closed_watchdog_stop` waits 30 s for an enforcing read that cannot come (`dg3:1918,1924-1939`), RECOVERY. | If its session still runs: its modded UI plus init's stock UI. Enforcing mid-session: EVIOCGRAB and su to the hub refused; the analog service may fail 4 times and `forget_mode()` resets ANALOG to O4 (A4). |

Boot counter: `attempts` is counted only by `tgd boot` and given back at the first healthy UI (`session.c:601-644,76-82,
857-868`). The attempt is open from `tgd boot`'s start (`:706`) until the modded UI is healthy, 35 s after its last spawn
(`:857-868`). A failure while it is open is a failed start (`:844,:878`); two such boots pause boot start until `tg arm`
(`tg_contract.h:136`; `session.c:629-635`). `tgd stop` while it is open writes attempts=0 and last_boot "ok (stopped from
a host)" (`:735-737`, A1), so option C never costs the counter. `started=` in the session file is wall clock, rewritten
at every spawn (`session.c:709,804,821,854,865`): not an age. Age = `/proc/<ui>/stat` against `/proc/uptime` (`:212-226`).
A starting session SIGTERMs every UI whose cmdline is `/system/bin/dji_glasses` or `dji_glasses` (`session.c:328-344`).
State after our normal exit (by code): /vendor ro, `/vendor/natartos` left (`dg3:1314-1316`); SELinux enforcing
(adopted) or permissive plus RECOVERY (unrestorable); one to two UIs; ANALOG likely broken until power-off;
`state/last_crash` holds our SIGTERM until a later healthy UI clears it (`session.c:863-864`, A7).

## 2. Read-only markers (adb after service mode, before any write)

| Marker | Read | Source |
|---|---|---|
| T1 installed | `[ -x /vendor/tinkerglass/current/bin/tgd ]`; also true for a RAM install | `tg_contract.h:13`; `pkg206:analog_menu.py:53-54` |
| T2 Permanent, RAM | `ls state/armed state/disabled`; RAM = `tgd status` field `ram` (A9, rule R); the tmpfs line of `/proc/mounts` is logged only (a Permanent can lie under a tmpfs) | `tgd.c:193,215-218`; `install.c:153-185,216-220` |
| T3 session | `cat /data/tinkerglass/run/session` = `mode=boot|start tgd=P ui=Q started=W healthy=0|1 dir=v...`; **live** = a `tgd` with `/proc/<pid>/cmdline` `.../tgd boot|start` (`pidof tgd`), or the inode of `run/session.lock` in a FLOCK line of `/proc/locks`; the file's fields count only when live and P is that pid, Q maps `/vendor/tinkerglass`. A file with no live session is **stale** (an unclean power loss leaves it, `:888` never ran): logged, ignored | `session.c:415-421,592-593,709,887-888,409` |
| T4 counter, record | `cat state/attempts last_boot last_crash`: logged, never shown (A7) | `tg_contract.h:67,70-71`; `session.c:52-58,200-208` |
| T5 analog | a) `run/analog/status` (`pid=`,`start=`,`tone=`,`value=`); b) `data/analog/analog.status` first line and age `$(date +%s)` minus `stat -c %Y`; c) `data/analog/service.lock` held: its inode (`stat -c %i`) in a FLOCK line of `/proc/locks`, or `pidof analog_view`; d) `data/analog/analog.conf` `mode=` | `entry.c:85,324-331,466-474,553,558`; `tg_status.h:166-200`; `view/view.c:652`; `view/service.c:32` (A3) |
| T6 SELinux | `getenforce; cat /sys/fs/selinux/enforce` (today's read) | `dg3:387-397` |
| T7 boot markers | `getprop init.svc.tinkerglass_boot init.svc.tinkerglass init.svc.dji_glasses`; `cat /proc/uptime /proc/sys/kernel/random/boot_id`; our marker `/data/local/tmp/natartos_tg_paused` | `tg:device/runtime/boot/boot.rc:22-32`; `session.c:388` |
| T8 O4 radio | `getprop init.svc.dji_sdrs_agent` (before: logged; after `tgd stop`: rule P) | `view/load.c:21-22,250-259,331-338` (A8) |
| T9 our watchdog | `WD_PROC`; when one runs, `sha256sum /data/local/tmp/natartos_watchdog.sh` against this build's `verify_dist` sum | `dg3:1359-1361,1056,1031` |
| T10 /vendor lock | `stat -c %i /vendor` and the FLOCK lines of `/proc/locks` naming that inode: tinkerglass' own write rule (LOCK_EX for an install, LOCK_SH for a session's admission and switch) | `tg:.../tgd/install.c:126-134`; `session.c:509,657,751` |

T5 (A3): **picture live** = T5b `state=viewing` at most 6 s old (written at least every 3 s, `STALE_MS`) and T5c held.
**Analog on** = T5c held in any state (searching, paused, picking a channel): a `tgd stop` then SIGTERMs `analog_view`,
and a SIGKILL after 3 s can leave the O4 radio in reset until power-off (A8). **Analog due** = T5c not held, T5d
`mode`, `locked` and `freq` all set (tinkerglass' own `was_analog`, `entry.c:478-483`) and T3's UI younger than 10 s:
the UI's thread resumes it ~5 s after a UI start and only then (`entry.c:50,487-496`). **Analog chosen** = T5d `mode=1`
with T5c not held and not due (e.g. `locked=0`, or the resume already ran): nothing will resume it, the user is told
to choose O4 (B1, O4 line). T5a counts only if `pid=` is T3's
`ui=` and `start=` is field 22 of `/proc/<pid>/stat`: it is rewritten at every UI start and never deleted, so a stale one
is ignored. `state=failed` with T5c free: `forget_mode()` ran, mode=0, not live. T5c is never probed with a flock of
ours: the analog thread probes that file the same way (`entry.c:324-331`); `/proc/locks` is a pure read.
**Rule R** (`tgd status`): only when T3 is live, at most once per run. Its shared non-blocking probe of `run/session.lock`
(`tg:device/runtime/common/tgc.c:180-188`) can only spoil a session taking that lock (a boot session then gives up for
that boot, `session.c:586-591`), which cannot happen while a live session holds it. Never in the B2b window.
`tgd stop` only inside rule S (it takes the same lock every 100 ms, `tgd.c:85-95`; with no session it starts init's UI
itself, `tgd.c:412-418`). Enforcing does not mean "no session" (`session.c:664`: switch gated by `boot &&` only).
All reads are `cat`/`ls`/`stat`/`getprop`/`pidof`//proc/`sha256sum` (`dg3:1056` runs it today), the class of today's pre-write reads and the rig's
`state_goggles` (`rig:run_live.py:262-263`); a missing or unreadable item is doubt. One decided exception (fix stage
after the code review): T5d `data/analog/analog.conf` absent reads as `mode=0`, as tinkerglass itself reads it
(`entry.c:396,468,480` and `channels.c:206,395`: a failed read gives an empty conf); present but unreadable is doubt
(B3), in TG_STATE (`t5d_rc`) and in rule S alike. SELinux counts only with both readings present and agreeing.

## 3. Options, ranked by safety, then usefulness

1. **(B) Refuse** while anything reads as doubt. Zero writes. Alone, the PC screen is unusable on Permanent goggles.
2. **(C) Hand over through tinkerglass' own stop**: `ulimit -c 0; /vendor/tinkerglass/current/bin/tgd stop` (A1, A2; the
   package's own stop, `pkg:analog_menu.py:716,867`). The session stops apps and its UI, starts init's UI, gives an
   open attempt back (`session.c:727-743`; `tgd.c:412-422`); `armed`, `disabled` and the trigger stay, so ANALOG returns at
   the next power-on with the same channel (`data/analog/analog.conf` `mode=1` kept, A1). Never `safe on` (A1: it writes
   `state/disabled`, `tgd.c:394-400`; the next power-on stays stock, `session.c:537-542`), so not `boot_never`
   (`pkg:analog_menu.py:864-869`).
3. **(C+) C, plus give the session back at our exit**: only `ulimit -c 0; runcon u:r:dji_services:s0
   /vendor/tinkerglass/current/bin/tgd start --detach` (A2; `pkg:analog_menu.py:656,733`), never init's `ctl.start
   tinkerglass` (known only if boot.rc was loaded this boot, setprop always "succeeds": A2, `tg:host/core/src/tgd.ts:93-96`).
   **Not in 1.7.1** (Return policy below).
4. **(A) Run beside the live session**: rejected (section 1).

**Chosen for 1.7.1: C for a healthy, analog-off, Permanent boot session, inside one guarded goggles command under the
analog lock; B for every other state with tinkerglass present; no C+.** Stage C1 alone ships B only (section 7).

### Exact rules (deploy and `--uninstall`)

- **Lock (L).** Scope: the picture run and `--uninstall`, in `sgl.main()`, **before the first adb or DUML action of
  the run** (before `reach_service_mode`, `sgl:1462`, whose bundled adb client restarts a server of another version and
  whose `kill_server` runs at `sgl:1544-1549`), whatever T1 later reads. Never on `--scan-report`, `--selfcheck`,
  `--restore-usb`: the analog CLI starts `--cli --scan-report` while it holds the lock (`pkg:analog_cli.py:203-204`).
  Path as the CLI resolves it: env `ANALOG_LOCK`, else `TMP`, else `TEMP` + `shramko-analog-goggles.lock`
  (`pkg:analog_cli.py:332-334`); `gui/analog_runner.py:114-115` (TMP, TEMP only today) gets the same order, one
  function for both, since it passes its path to its child as `ANALOG_LOCK` (`:179`). Take: `mkdir`,
  non-blocking, then at once the file `owner` with `analog goggles-link-<version> pc-screen, pid <P>, <YYYY-mm-dd
  HH:MM:SS>` (P = `os.getpid()` of the process that runs `main()`: the GUI process for a window session, which runs
  `main()` in a worker thread, `gui/stream.py:3`; in the onefile exe the Python child, which outlives a killed
  bootloader; no spaces in the two tokens; under 90 characters). Their takeover (`pkg:analog_cli.py:245-260`:
  `re.match(r'analog \S+ \S+, pid (\d+), ', owner[:90])`, then `pid_alive`) parses our line: a live P is `busy` for
  them (their `pid_alive` is True also for access denied and pid <= 0), a dead P is freed and taken once, so a killed
  Goggles Link never blocks the panel. Our side uses the same regex and their `pid_alive`: their line with a dead pid is
  freed and taken once; **our own line (this pid, our two tokens) is re-entrant** (every later round's `deploy` finds
  it held and goes on); any other live owner, an unreadable owner (they write it just after `mkdir`) or a line that
  does not match: B6 (text by the owner's first token, B6a/B6g/B6), raised before any adb call or DUML send. Held to the
  run's last exit step (`stop_once` in `main()`'s `finally`, `sgl:2051-2069`, its watchdog wait included), freed only
  then. `deploy`'s `coexist_gate` refuses B6 if T1 reads installed and the run does not hold the lock (a caller that
  skipped `main()`). A reused pid only delays a takeover until that process ends. A killed run frees the lock by pid
  death while our goggles-side watchdog may still run: it carries rule E's check and the `foreign` skip (below).
- **Kill-server rule.** `_analog_run_live()` (`sgl:2387-2393`, today only the GUI's journal) is also True while the lock
  holds a live owner that is not this process (read-only: their regex and `pid_alive`, no `mkdir`): then
  `reach_service_mode` sends no `kill_server` (`sgl:1544-1549`) and `_stop_bundled_adb` stops nothing (`sgl:2410`). On a
  `--scan-report` started by the CLI that costs the stale-server restart; the CLI waits on us (`subprocess.run`,
  `pkg:analog_cli.py:203`), and it only starts 1.6.6-1.7.0 builds by known SHA-256 today (`:196-197`).
- **Reads.** `tg_state(adb)`: one shell command printing T1-T10 with an end marker (like `WD_PROC`, `dg3:1359-1361`).
- **No T1.** Enforcing: today's path. Permissive: today's adopt path, its line reworded "SELinux was already permissive
  (cause not known)" (`dg3:711-712`; the analog Temporary leaves it so, `pkg206:analog_menu.py:495-509`).
- **T1: decision order** (first match wins; every result but `today_e`, `owner_tg` and C is a refusal with zero writes,
  raised as `TgRefused`, a Fatal that `stream_rounds` never retries, below):
  1. **B8**: T9 shows a running watchdog whose script hash is not this build's (or unreadable): an older version's
     watchdog would start init's UI beside tgd's and write enforcing (`wd:140,164-193`). A watchdog with our hash
     (this run's earlier round, or a killed run of this version) is not B8: it skips `start` beside a `foreign` UI and
     never writes enforcing while T1 reads installed; `take_guard` ends it as today.
  2. **B2b**: `init.svc.tinkerglass_boot`=`running` (`tgd boot` before its daemonize, `session.c:456-470`) or uptime <
     180 s, any SELinux reading: early in a boot `tgd boot` may still be in its gates (Enforcing) or between `unlink`
     and `write_session` (`session.c:593,664,709`, Permissive with no `run/session` yet); trigger ~11 s after the stock
     UI (`tg:docs/safety.md:109`). Rule R never runs here.
     **Corrected 14.12.2026 (fix/171-b2b):** `tgd boot` never daemonizes: `tg:device/runtime/tgd/tgd.c:513` calls
     `cmd_session(1, 0)` (detach 0, `session.c:508` skips `daemonize`), and `session.c:713` is its supervisor loop
     until a stop (`:727-743`). So `tinkerglass_boot` (oneshot, `boot.rc:22-26`) reads `running` for the whole
     Permanent session. Live in G8 of 1.7.1 (d6a33f1): B2b three times at uptime ~8600 s beside a live boot session
     under Permissive; the pause path was never reached. Rule 2 now: uptime < 180 s, or `tinkerglass_boot` running
     **without** an established session (`session_ok`: live tgd, its UI maps `/vendor/tinkerglass`, mode boot|start).
  3. **Our marker for this `boot_id`** (we stopped the session earlier this power-on): T3 live `mode=boot` -> **B4**,
     terminal, never a second `tgd stop`; T3 live `mode=start` -> B7 (`ram`=true) or B7b; Enforcing -> B3; else owner
     `tinkerglass`, no handover (a later round or a second run in the same power-on).
  4. **T3 live**: rule R. `ram`=true: B7. `mode=start`, `ram`=false: **B7b** (a Permanent started from a computer: the
     package's install ends with `start --detach`, `pkg:analog_menu.py:656`; a host update switches a boot session to
     `mode=start`, `session.c:786-790`). `mode=boot` under Enforcing, or `armed` absent or `disabled` present: B3.
     `mode=boot`, Permissive, `armed`, no `disabled`: owner `tinkerglass` (A5: no boot_id record exists in tinkerglass;
     `mode=boot` with a held `session.lock` means its switch succeeded this power-on, `session.c:664-672`); then B1 if
     picture live or analog on, B1 (O4 line) if analog chosen, B2 if `healthy=0` or analog due, else C. Live but
     `run/session` unreadable: B3.
  5. **No live T3** (no file, or a stale one: logged only). B3 if `init.svc.tinkerglass` is `running` or
     `init.svc.dji_glasses`=`stopped` with no UI of ours. Enforcing: today's path under rule E (our own permissive
     write, never undone; text E2); a stale file never gives B3. Permissive: B3 (no session and no marker: who switched
     it is not known; T4 logged, no crash-loop wording, A7).
- **/vendor rule (V).** With T1, every `remount rw` of `/vendor` (deploy `dg3:1215-1237`, `--uninstall`) runs in one
  shell command behind a T10 check: a FLOCK line on `/vendor`'s inode prints `REFUSED_B10` and remounts nothing; the
  check runs again in the same shell right before the remount, so the window left is the remount itself. Lock L does
  not cover tinkerglass' own host tool or a session switch; T10 does, as far as it is a read. Holding their LOCK_SH
  ourselves (toybox `flock`) would close the window; not verified on these goggles, later. Without T1: today's commands.
- **Rule E (enforcing).** While T1 reads installed (or is doubt) nothing of ours writes enforcing: no restore file,
  `_owed()` False, `restore_enforcing` and `_closed_watchdog_stop` neither write nor wait, and the watchdog checks
  `[ -e /vendor/tinkerglass ]` right before its write and skips it with a log line. Reason (A4): enforcing mid-session
  can make the analog service fail 4 times, `forget_mode()` resets ANALOG to O4 (`view/service.c:34,154,259,275`); the
  watchdog check also covers a panel that took over a dead run's lock and started a session while our watchdog waits.
- **Owner tinkerglass** means: no `_adopt_permissive`, no address search, no devmem, no restore file, no `_owed()`;
  `tmp_probe` ignores `Permissive` for the order; start log from `mode=` (texts below).
- **C order.** (1) GUI P1, or `--pause-analog` on `--cli` (else B5); asked after the reads, lock held. (2) `_done(
  DONE_TG_PAUSED)`. (3) **Rule S**, one goggles shell command, adb timeout >= 35 s (`TGD_STOP_WAIT_MS` = 26 s,
  `tgd.h:44`): prints `S_BEGIN` first; re-reads T3 and T5; same `tgd=`,`ui=`, `mode=boot`, `healthy=1`, no picture
  live, analog not on, T5d `mode=0` (with `healthy=1` the UI is over 35 s old, so a `mode=1` is "chosen", never "due"),
  else print `REFUSED_B1`/`REFUSED_B2`/`REFUSED_B3` and stop nothing; then write the marker (`boot_id` + the session
  line) and run `ulimit -c 0; /vendor/tinkerglass/current/bin/tgd stop`; prints `S_END rc=<n>` last. (4) Output
  without `S_BEGIN` (adb dropped while P1 was open or before the shell ran): the round is lost (the "went away" path);
  the next round's reads decide: no marker for this `boot_id` and the same live session = the stop was never sent, C
  again with P1 asked again (`DONE_TG_PAUSED` cleared); a marker = rule 3 above. `S_BEGIN` without `S_END`, a timeout
  or a non-zero `rc`: re-read T3 and `init.svc.dji_glasses`, then B4 or go on. (5) Wait for one UI, mapping neither
  tree, at least 20 s old (`tg:docs/safety.md:104-110`; `/proc` age as `session.c:212-226`), **at most 60 s** after
  the stop returned; when the bound runs out: B9 (power-cycle text) and E1, `inject.sh` never runs. (6) **Rule P**: `init.svc.dji_sdrs_agent` =
  `running` within 10 s after the stop returned (A8: `radio_stock` sets the agent back to 1 and returns without waiting,
  `load.c:331-338`); else log it, set `radio_not_back`, the run goes on (the PC screen does not use the radio) and every
  end text adds R1. Never `setprop dji.sdrs_agent_service` (A8: unverified). `tgd stop` is never retried, and never
  sent twice in one power-on (rule 3: our marker plus a live session is B4).
- **Terminal refusals.** Every B code (B1-B10, B4 and B9 included) is `TgRefused(code, text)`, a `RuntimeError` like
  `TmpRefused` (`dg3:550`); `stream_rounds` catches it right after `TmpRefused` (`sgl:2300-2301`), before `(RuntimeError,
  SystemExit)` (`sgl:2302`, which retries up to 5 rounds when the goggles look gone, `:2306-2316`), and raises Fatal at
  once: no second round, no second DUML service-mode command. After `DONE_TG_PAUSED` the end text is E1 (Unwind).
- **Return policy (decided: no C+ in 1.7.1).** A tgd started from our adb shell stays in adbd's cgroup (`daemonize` only
  calls `setsid`, `session.c:456-478`; `boot.rc:34-35`; `tg:device/runtime/tgd/usb.c:22-25`) and dies with adbd, its
  modded UI too, after init's UI was stopped; nothing brings a UI back (A2): a black eyepiece until power-off. Our code
  never writes `sys.usb.config` nor stops or starts adbd on Goggles 3 (grep of dg3, wd, `inject.sh`, sgl: the only gadget
  switch is the N3 flag, `sgl:214`; the exit's `adb kill-server` is the PC's server, `sgl:2397-2420`). Not proven safe:
  (a) every later round and every later run in the same power-on that does not see adb sends the DUML service-mode
  command (`sgl:1497-1500,1656-1665`), and the analog CLI starts such a run itself (`pkg:analog_cli.py:203-205`); (b) the
  goggles leave service mode by themselves (issue #9, every ~20 s on one PC) and `init.e3t.usb.rc` stops adbd when
  `sys.usb.config` goes to `none` (`docs/releases/1.3.2.md:19-21,57-60`): the reason our watchdog leaves adbd's cpuacct
  group (`wd:266-277`, `dg3:1675-1711`). So no `tgd start`, `ctl.start`, ping/pong; the end text asks for a power cycle
  (Permanent starts by itself, A2). Later: the package's v0.5.2 `pause`/`resume` verbs (A2) replace rule S's command.
- **Unwind.** `_STEP_DONE` reset (`dg3:1191`) moves before the handover; the handover has its own try/finally before
  `take_guard` (`dg3:1193`; deploy's try opens at `:1196`). With `DONE_TG_PAUSED` every exit, Ctrl+C included, ends with
  E1; `stopped_before_selinux_line` (`dg3:745-755`) and the H8 text never say "nothing was changed".
- **UI classes.** `UI_STATE` gets `foreign=` for a `dji_glasses` mapping `/vendor/tinkerglass`; `_stock_ok` needs no
  `foreign`; `restore_stock_ui` sends no `start dji_glasses` while a `foreign` UI runs (`dg3:1505-1506`). Same in the
  watchdog: `stock_glasses` (`wd:106-110`) excludes it and `restore_stock_ui` skips its `start` (`wd:140`) with a log line.
- **Uninstall with owner tinkerglass** (`dg3:2155-2185`): no `take_guard` watchdog, no SELinux step (else its
  `stop_by_watchdog` starts init's UI beside tgd's, `dg3:2125`, `wd:140,210-228`). The PC alone: pkill bridge, kill our
  loop and UI, no `start` while `foreign` runs, rw, rm, ro, check. Other T1 states: deploy's B rules and rule E.

### User texts (English; P1, E1 and R1 are "by code" until G8 steps 8-9 pass, results recorded)

- P1: "These goggles have Analog FPV (Permanent). The PC screen pauses it: ANALOG leaves the goggles' menu until you
  switch the goggles off and on. Continue?"
- B0 (stage C1 only, the C state): "Analog FPV (Permanent) runs on these goggles, and this version cannot pause it.
  Nothing was changed on the goggles."
- B1: "Analog FPV is showing its picture now. Choose O4 in the goggles' menu, then start the PC screen again. Nothing
  was changed on the goggles." Analog on without a picture: "Analog FPV is on (searching or waiting for a channel). ..."
  then the same O4 line. Analog chosen (rule 4): "Analog FPV is chosen in the goggles' menu. ..." then the same O4 line.
- B2: "The goggles are still starting Analog FPV. Wait one minute, then start again. Nothing was changed on the goggles."
- B2b: "The goggles are still starting. Wait one minute, then start again. Nothing was changed on the goggles."
- B3: "Analog FPV is installed, but this program cannot tell its state. Open the Analog FPV panel (Status, Boot off or
  Remove), or switch the goggles off and on, then start again. Nothing was changed on the goggles."
- B4: "Analog FPV did not pause when asked, so the PC screen did not start. Switch the goggles off and on."
- B5 (CLI): "These goggles have Analog FPV (Permanent). Add --pause-analog to pause it until the next power-on."
- B6a (owner token not `goggles-link-*`): "The Analog FPV panel or its command line is working on the goggles. Start
  again when it has finished. Nothing was changed on the goggles."
- B6g (owner token `goggles-link-*`, another process): "Another Shramko Goggles Link window or command is working on
  the goggles. Start again when it has finished. Nothing was changed on the goggles."
- B6 (owner unreadable or not matching): "Another program is working on the goggles (the Analog FPV panel or Shramko
  Goggles Link). Start again when it has finished. Nothing was changed on the goggles."
- B7 (`ram`=true): "Analog FPV was started from a computer (Temporary). End it in the Analog FPV panel first. Nothing
  was changed."
- B7b (`ram`=false, `mode=start`): "Analog FPV was started from a computer. Switch the goggles off and on, then start
  again. Nothing was changed on the goggles."
- B8: "A run of another version of this program is still ending on the goggles. Wait two minutes, then start again."
- B9 (after C, rule S step 5 bound): "The goggles' own screen did not come back after Analog FPV paused, so the PC
  screen did not start. Switch the goggles off and on." Then E1.
- B10 (rule V): "Analog FPV is being installed, updated or started on the goggles. Wait one minute, then start again.
  Nothing was changed on the goggles."
- Log, start: `mode=boot`: "SELinux was already permissive: tinkerglass' boot start switched it at power-on. This run
  writes nothing to it." Marker: "... permissive since this program paused Analog FPV earlier in this power-on."
- E1 (after C): "The PC screen has ended. Switch the goggles off and on to get ANALOG back. SELinux stays permissive
  until then, as Analog FPV set it."
- E2 (T1 + Enforcing, today's path): "SELinux stays permissive until you switch the goggles off and on: Analog FPV is
  installed, and this program does not switch SELinux back while it is."
- R1 (rule P failed): "The goggles' own O4 radio did not come back after Analog FPV paused. Switch the goggles off and
  on before you fly."

## 4. Rig change (`rig:run_live.py`, `rig:live_lib.py`)

- New precondition `--goggles-state tinkerglass`: `rig:run_live.py:790-792` accepts `Permissive` only with T1, T2 armed,
  `ram` false, T3 `mode=boot healthy=1` live, analog off and not due, /vendor ro, nothing of ours, no watchdog.
  `check_after`/`goggles_back` (`rig:live_lib.py:240-250,407-422`) in that mode expect Permissive after C.
- `state_goggles` (read-only) adds T1-T10 before and after (T9 hash and T10 `/vendor` inode included): `getenforce`, enforce file, mount lines, `pidof tgd` +
  cmdline, `pidof analog_view`, `/proc/locks`, `analog.status` with its age, `analog.conf`, per-pid maps of
  `dji_glasses`, the `init.svc` props incl. `dji_sdrs_agent`, uptime, `boot_id`, our marker, `run/session`,
  `run/analog/status`, `state/*`, `tail -n 40 log/tinkerglass.log`, our watchdog and inject log tails. `tgd status`
  only under rule R.
- Verdict lines: attempts and last_boot before = after; no new "killed by signal" in last_crash; after C: no session,
  one `dji_glasses` mapping neither tree, `dji_sdrs_agent` running, no enforcing write in any of our logs.

## 5. G8 coexist checklist (fixed build, lead, goggles lock, evidence under `.../train-171/analog/coexist/`)

1. Power on, wait at least 180 s. R0: Permissive, ro, nothing of ours, `tgd boot` healthy, attempts 0, O4 chosen.
2. B1: ANALOG (bench drone picture), PC screen: B1, R1 = R0. ANALOG searching (no drone): B1 "on". O4: picture present.
3. B2b (only once rule B2b is built and tested): power cycle, PC screen within 180 s of power-on: B2b, zero writes,
   one round only; `tinkerglass_boot` and uptime logged; attempts unchanged and last_boot "ok" after 180 s.
4. O4 -> PC screen -> P1 -> log: owner line, rule S ok, marker written, UI age wait, rule P running, no SELinux search
   or write -> 60 s.
5. Exit -> R2: Permissive, ro, nothing of ours running, no session, one stock `dji_glasses`, `dji_sdrs_agent` running,
   attempts and last_boot as R0, no new last_crash, E1.
6. Second PC-screen start in the same power-on: no B3, no handover, picture 60 s, exit as step 5.
7. Goggles' menu without a power cycle: ANALOG absent (C); O4 picture present.
8. Power cycle -> R3: `tgd boot` healthy, ANALOG in the menu, ANALOG picture, back to O4; attempts 0, last_boot "ok".
9. Record 4-8 against P1, E1 and R1; only then they lose "by code".
10. `--uninstall` with `/vendor/natartos` present and a live session: no watchdog started, exactly one `dji_glasses`
    (tgd's), no `start dji_glasses` in any log, session and its files untouched.
11. Temporary (goggles after Remove, Temporary started in the panel): PC screen gives B7, zero writes.
12. Boot off in the panel, power cycle (Enforcing, T1, no session): PC screen 60 s, exit: Permissive, E2, the watchdog
    log has the skip line and no enforcing write.
13. Lock: the panel's `status` during a PC screen run says `busy` naming Goggles Link; after the GUI is killed, `status`
    takes the lock over (owner pid dead). A CLI verb by hand (`analog_menu.ps1`, lock held): a PC screen start gives B6a
    with no adb line and no DUML send in its log.
14. Not run: a 1.7.0 run on these goggles; two UIs at once; 01.00.1400 (not verified).

Only a live run can settle: whether the 1600 structural search finds one match; whether adb comes up before `tgd boot`'s
gates; whether the root shell reads `/data/tinkerglass`, `/proc/locks` and the props under enforcing; toybox `stat -c`
and `date +%s` on these goggles; whether O4 comes back a few seconds after `tgd stop` (A8: estimate); whether adbd's
group is killed before power-off; `boot_id` readable; what two UIs do to planes, buttons, DUML; behaviour on 1400;
the FLOCK line format of `/proc/locks` for `/vendor` (T10) and for `session.lock`; whether adbd restarts when the DUML
command reaches goggles already in service mode.

## 6. Answers of the analog lead (closed 13.12.2026)

Source: the analog lead's answers of 13.12, ~16:35 and ~17:10 UTC, from tinkerglass f5042f0 code (full text with line
refs kept in the lane notes); nothing verified on goggles unless said.

1. `tgd stop` without `safe on` under their lock: **yes** (A1). It writes `run/stop.req` only (`tgd.c:412-422`,
   `session.c:727-743`); the O4/ANALOG choice (`data/analog/analog.conf` `mode=`) and mod settings (`config/analog.conf`)
   survive stop and power-off (`entry.c:79-92,552`; `view/service.c:275`). `safe on` would harm. Rules: C, section 3.
2. Give the session back: the only code path is `runcon u:r:dji_services:s0 .../tgd start --detach` from the adb shell;
   init's `ctl.start` is no path (`tgd.ts:93-96`); a shell-started tgd dies with adbd (`usb.c:22-25`, `boot.rc:34-35`);
   1.7.1 calls the two tgd commands itself under their lock; v0.5.2 adds `pause`/`resume` (A2). Rule: Return policy.
3. Status: `run/analog/status` `pid=` is always the modded UI (`entry.c:466`, `tg_status.h:187-196`), rewritten at every
   UI start, never deleted: check `pid` with `start=`. Picture live = fresh `state=viewing` in `data/analog/analog.status`
   plus `service.lock` held; `analog_view` is several processes (A3). Rule: T5.
4. Enforcing mid-session: nothing checks it, `tgd status` looks normal; possible 4 failures -> `state=failed`,
   `forget_mode()`, ANALOG reset to O4 (A4, `view/service.c:34,154`). Rule: E.
5. No "permissive by tgd this boot" record with a `boot_id` (A5; `session.c:52-58`); use `mode=boot` with a held
   `session.lock`, and our own `boot_id` marker as analog does in `data/analog/radio` (`entry.c:388-389`). Rule: owner.
6. PC Display (`pcdisplay_bridge`): in the pinned zip but not installed (`mods=('analog',)`), needs tinkerglass' USB mode
   (which they keep off) and takes the same display lease as the analog picture (A6). Not a path: keep our PC screen.
7. `last_crash`: cleared only by a healthy UI, may be from an earlier power-on, their package does not read it; no need
   to warn users (A7, `session.c:200-208,861-864`). Rule: T4 logged only; B3 without crash-loop wording.
8. O4 radio after SIGTERM: `radio_stock` gives it back in ~2.2 s of the 3 s by code; after SIGKILL the radio can stay in
   reset until power-off (A8, `load.c:250-283,329-338`). Rules: B1 on "analog on" (no stop while `analog_view` runs), P.
9. tmpfs on `/vendor/tinkerglass` = RAM: yes, but prefer `tgd status` field `ram` (`tgd.c:193`, `install.c:216-220`);
   a Permanent can lie under it (A9). Rule: T2 by rule R, B7.

## 7. Code plan

Fake adb for all new tests: a dict of command prefixes to scripted answers (sequences for re-reads), recording every
command; "zero writes" = none of `remount`, `tgd stop`, `tgd start`, `safe`, `setprop`, devmem, push, `setsid`, `mkdir`,
`rm`, `>` reached the goggles. Before each stage's commit run every test file under `tests/` and `mac-app/backend/tests/`
that greps a changed name. NEG against `b5b3a90`: `neg_control.py --repo <wt> --ref b5b3a90 --files <the stage's changed
source files> -- <pytest of the stage's new test file>` must print NEG OK.

**Stage C1: detection, refusals with zero writes, SELinux ownership, watchdog rule, `--uninstall`.** Ships B only.
- New `orchestrator/tg_coexist.py`: `TG_STATE` (one shell text, T1-T10, end marker), `parse_tg_state(text)` (dict plus a
  `doubt` list; T3 liveness by `pidof tgd` + cmdline or `session.lock` in `/proc/locks`, stale file flagged),
  `tg_status_ram(adb, st)` (rule R), `decide(st, wd_sha)` (the T1 decision order: `today`, `today_e`, `owner_tg`, `C`,
  `B1`, `B1_on`, `B1_o4`, `B2`, `B2b`, `B3`, `B4`, `B7`, `B7b`, `B8`), `TgRefused(RuntimeError)` (`code`, `text`),
  `VENDOR_RW` (rule V: the T10 check, `REFUSED_B10`, then the remount, one shell), `AnalogLock` (`lock_path()`:
  `ANALOG_LOCK`, `TMP`, `TEMP`; `take()` re-entrant for this pid's own line, B6a/B6g/B6 by the owner token; `free`;
  `other_live()` read-only, for the kill-server rule; their regex and `pid_alive`), `TEXTS`.
- `dg3`: `coexist_gate(adb, log)` called by `deploy` after `vendor_gate` (`:1190`), `C` -> B0 in this stage, B6 if T1
  and the run's lock is not held; rule V in `deploy`'s and `uninstall`'s remount rw when T1;
  `SESSION['selinux_owner']`, `SESSION['tg_installed']`; `_adopt_permissive` (`:700-717`), `selinux_permissive`
  (`:758-789`), `_owed`, `restore_enforcing` (`:1528-1544`), `_closed_watchdog_stop` (`:1909-1939`), `take_guard`/
  `tmp_probe` (`:1720-1746,1817-1832`), `UI_STATE`/`ui_state`/`_stock_ok`/`restore_stock_ui` (`:1379-1406,1478-1521`),
  `uninstall` (`:2155-2185`).
- `wd`: `foreign` exclusion in `stock_glasses`, `restore_stock_ui` skip, the rule E check before the enforcing write;
  new hash in the `verify_dist` sums (`dg3:1031`).
- `sgl`: `main()` takes the lock before the first adb or DUML action for the picture run and `--uninstall` (never
  `--scan-report`, `--selfcheck`, `--restore-usb`) and frees it in its `finally` after `stop_once`; `_analog_run_live()`
  also True on `AnalogLock.other_live()`; `stream_rounds` catches `deploy.TgRefused` before `(RuntimeError,
  SystemExit)` -> Fatal, never retried. `gui/analog_runner.default_lock_path()` -> `AnalogLock.lock_path()`.
  `sgl`, `gui/stream.py`: refusal codes to texts.
- Tests `tests/test_tg_coexist_detect.py`: (1) parse every T row; a missing item is doubt -> B3. (2) each B state with
  zero writes: B1 (fresh viewing + lock), B1_on (lock, searching), B1_o4 (`mode=1 locked=0`, UI 5 s old; and `mode=1
  locked=1 freq=5800`, UI 40 s old), B2 (`healthy=0`; due = `mode=1 locked=1 freq=...`, lock free, UI 5 s old), B2b
  (Enforcing + `tinkerglass_boot` running with no established session; Permissive, no `run/session`, uptime 60 s;
  any state at uptime 179 s; not `tinkerglass_boot` running beside a live boot session at uptime 8609 s, 14.12),
  B3 (live session unreadable; Permissive, no live T3, no marker, uptime 400 s), B7 (`ram` true), B7b (`ram` false,
  `mode=start`), B8 (watchdog with another hash; hash unreadable). Stale-file fixtures (dead `tgd=` pid, `session.lock`
  not held, uptime 400 s): Enforcing -> `today_e`, never B3; Permissive -> B3. Watchdog with our hash -> no B8.
  (3) stale: T5a pid or start mismatch ignored; viewing 7 s old not live; `failed` not live.
  (4) rule R: no `tgd status` without a live T3, at most once, never in B2b. (5) lock: our owner line matches their
  regex; live pid refused by their rule, dead pid taken over; their dead line taken once by us; our own line
  re-entrant; path order `ANALOG_LOCK`, `TMP`, `TEMP` (also the runner's); B6a/B6g/B6 by token with **zero adb
  commands and no DUML send** (fake adb and fake serial); `--scan-report` neither takes nor reads it for a refusal;
  held through `stop_once`, freed after it, on Fatal and on KeyboardInterrupt; a live other owner -> no `kill_server`
  in `reach_service_mode` (fake clock past 45 s) and `_stop_bundled_adb` stops nothing. (6) Permissive + T3 boot: no
  devmem or search, `selinux_wrote` False, no "earlier run" (fails today).
  (7) rule E: T1 + Enforcing: no restore file, no enforcing write, no 30 s wait (fake clock), E2. (8) `foreign`:
  `_stock_ok` False, no `start dji_glasses`. (9) `uninstall` with owner tinkerglass: no watchdog, no SELinux step.
  (10) watchdog (fake /proc and `WD_` env as the existing watchdog tests): tinkerglass UI -> no `start`;
  `/vendor/tinkerglass` present -> no enforcing write, the log line. (11) C state -> B0, zero writes. (12) controls
  (pass on both): no T1 keeps today's commands byte for byte (adopt line text aside). (13) rule V (fake adb): a FLOCK
  line on `/vendor`'s inode -> B10 and no `remount`, in `deploy` and in `uninstall`; a FLOCK on another inode -> the
  remount runs. (14) terminal: a B code in round 1 with the goggles "gone" -> Fatal, `rounds` 1, one DUML send.

**Stage C2: handover, post-stop checks, return policy, user texts.**
- `tg_coexist.py`: `TG_STOP` (rule S text with `S_BEGIN`/`S_END rc=`), `handover(adb, st, log, ask)` (the S marks:
  lost round, B4), `after_stop(adb, log, clock)` (UI age with the 60 s bound -> B9, rule P), `end_lines(session)` (E1,
  E2, R1), `TG_RETURN_SESSION = False` with the Return policy reason.
- `dg3`: `deploy` unwind (`_STEP_DONE` reset before the handover, own try/finally, `DONE_TG_PAUSED`),
  `stopped_before_selinux_line` (`:745-755`), the H8 text. `sgl`: `--pause-analog`, B5, `stream_rounds` (`:2257`)
  later rounds through the marker rule. `gui/stream.py`: P1 after the reads, the end lines.
- Tests `tests/test_tg_coexist_handover.py`: (1) rule S before any `remount`; the stop text exactly `ulimit -c 0;
  /vendor/tinkerglass/current/bin/tgd stop`; adb timeout >= 35 s; no command in any test holds `safe on`, `tgd start`,
  `ctl.start`, `dji.tinkerglass.ping` or `setprop`. (2) TOCTOU: the fake turns viewing fresh, the lock held or `mode=1`
  between the reads and S -> `REFUSED_B1`/`REFUSED_B2`, no stop. (3) `inject.sh` only after one UI of neither tree is
  >= 20 s old (fake clock); timeout, non-zero `rc` or `S_BEGIN` without `S_END` -> re-read -> B4, whose text has no
  "nothing ... put on"; no `S_BEGIN` (adb lost while P1 was open) -> round lost, next round: no marker, same session
  -> P1 asked again, `DONE_TG_PAUSED` cleared; no UI 20 s old within 60 s -> B9 and E1, `inject.sh` never sent.
  (4) rule P: `running` -> no R1; `stopped` for 10 s -> R1 in every end text, the run goes on, no `setprop`.
  (5) `--cli` without `--pause-analog` -> B5; P1 declined -> zero writes. (6) later rounds and runs: second round, same
  `boot_id`: owner tinkerglass, no handover, no B3; other `boot_id`: B3; round 2 finds this run's own owner line: no
  B6; round 1's watchdog (our hash) still running: no B8, `take_guard` ends it; live `mode=boot` T3 plus our marker
  for this `boot_id` -> B4, `tgd stop` sent once in the whole run; live `mode=start` plus marker -> B7b; each of these
  B codes -> Fatal with no further round and no further DUML send.
  (7) Ctrl+C after `DONE_TG_PAUSED`: E1, never "nothing was changed". (8) exit after C: E1, no `tgd start`,
  `TG_RETURN_SESSION` False. (9) RAM fixture through 1-4: B7.

## Adversary round 2 (rev 3, at `31362b9`; verdict HOLD; applied in rev 4)

Every cite below was re-read for rev 4; all 8 findings hold, none refuted.

1. (major) Lock L too late and freed too early. Holds: `reach_service_mode` runs before `deploy` and calls `kill_server`
   (`sgl:1544-1549`); `_analog_run_live()` reads only the GUI's journal (`sgl:2387-2393`), so a CLI run by hand is not
   seen; the CLI starts `--cli --scan-report` under its lock (`pkg:analog_cli.py:203-204`); its path is `ANALOG_LOCK`,
   `TMP`, `TEMP` (`:332-334`). Applied: rule L (taken in `main()` before any adb or DUML action, held to the end of
   `stop_once`, never on `--scan-report`, the CLI's path order, also in the GUI runner), the kill-server rule.
2. (major) Later rounds. Holds: `deploy` runs every round (`sgl:2273-2296`), generic errors retry up to 5 rounds
   (`sgl:2302-2316`). Applied: (a) our own owner line is re-entrant; (b) B8 only for a watchdog of another hash (T9);
   (c) `TgRefused`, never retried ("Terminal refusals"); (d) decision rule 3 (marker plus live session = B4, no second
   `tgd stop`). C2 test (6) extended.
3. (minor) /vendor flock. Holds: `tgd_lock_vendor` flocks the `/vendor` directory (`tg:.../tgd/install.c:126-134`),
   LOCK_SH at admission and switch (`session.c:509,751`). Applied: T10, rule V (B10, zero writes), C1 test (13).
4. (minor) Early-boot B3. Holds: `run/session` is unlinked at `session.c:593` and written at `:709`, the switch at
   `:664`; `tgd boot` daemonizes (`:456-470`; wrong, see rule 2's 14.12 correction: it runs in the foreground for the
   whole session); a stale file outlives a power loss. Applied: decision rule 2 (B2b on
   `tinkerglass_boot` running or uptime < 180 s), T3 liveness by process or held `session.lock`, stale files ignored,
   B3 text adds the power cycle; fixtures named in C1 test (2).
5. (minor) Analog due. Holds: `was_analog` = `mode && locked && freq` (`entry.c:478-483`), resume only at UI start
   (`:487-496`). Applied: "due" redefined with the UI age < 10 s, "chosen" -> B1 O4 line (`B1_o4`), fixtures.
6. (minor) B7 on `mode=start`. Holds: `pkg:analog_menu.py:656` (`_install`, `:623`) and `session.c:786-790`.
   Applied: B7b for `ram`=false.
7. (minor) C order. Holds as stated. Applied: `S_BEGIN`/`S_END` marks with the lost-round branch, B4 without "nothing
   ... put on", step (5) bound 60 s -> B9 + E1, no `inject.sh`; C2 test (3).
8. (minor) B6 text. Applied: B6a, B6g, B6 by the owner token.

Not settled by code (live only, section 5 list): FLOCK line format on these goggles; whether adbd restarts when the
DUML command reaches goggles already in service mode; holding tinkerglass' LOCK_SH from our shell (toybox `flock`).

## Rev 3 (changes against rev 2)

- Section 6 closed with A1-A9; `pkg:` cites moved to the final 570d9d16 package where rechecked, the rest `pkg206:`.
- Stop command fixed to `ulimit -c 0; .../tgd stop`, never `safe on`; lock L: the package's default path and an owner
  line their takeover regex parses (live pid busy, dead pid taken over), our side the same rule.
- T5 redefined (A3): picture live = fresh `state=viewing` + `service.lock` held (via `/proc/locks`), T5a with pid+start;
  new "analog on" (B1) and "analog due" (B2) states; T5c never probed with a flock.
- `tgd status` allowed under rule R (live session only) for `ram`; the tmpfs line is logged only.
- New T8 and rule P (`init.svc.dji_sdrs_agent` after the stop, R1, never set the property).
- New rule E: never write enforcing while tinkerglass is installed (also in the watchdog); T1 + Enforcing keeps our own
  permissive until power-off (E2).
- C+ decided: not in 1.7.1 (DUML service-mode command on later rounds and runs, self-exit of service mode); init path
  dropped. B3 lost its crash-loop wording (A7). Files, functions and tests moved to section 7 (stages C1, C2); G8 12-13.

## Adversary round 1 (rev 2)

All 15 findings held and were applied (F1-F15: T1+Enforcing, B2b, rule S, uninstall and watchdog `foreign`, B7, marker,
T5 states, C+ through init (dropped in rev 3), boot counter, rule S timeout, `DONE_TG_PAUSED`, `boot_never` precedent
(rejected in rev 3), texts, lock L, G8 steps). Also found: `tgd stop` with no session starts init's UI
(`tgd.c:412-418`); an old run's watchdog that still runs would do the 1.7.0 harm (B8).
