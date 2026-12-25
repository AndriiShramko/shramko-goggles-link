# Lane 190-foreign-mods: other programs' mods on the goggles

Research and design, no program code. Branch `lane/190-foreign-mods` from origin/main `e557756c`, 23.12.2026.
Question of the owner: many projects now install something on the goggles; does our software conflict with theirs, and
can it find, name and clean what is left there?

## Status

- [x] Vendor sources cloned read-only to `E:/ggl-190/src/<name>` (commits in "Vendors"); nothing was run or installed
- [x] What we do today, in both repositories
- [x] Vendor footprints with file:line
- [x] Conflicts, lag question, user reports (counts)
- [x] Design: scan, data file, states, texts, report line, tests
- [x] Build stages with file counts and risk
- [x] **Build (187-foreign-mods), part B = H3b:** uninstall removes our files by name and hash (`orchestrator/receiver_files.py`,
      `deploy_goggles3._receiver_remove` / `_receiver_check`); tests `tests/test_190_receiver_files.py`, NEG OK on origin/main
- [x] **Build part A = stage 1:** `orchestrator/foreign_mods.json` + `foreign_mods.py`, scan after the picture, Raven's name (H1), `0x0541`
      and `0x0542` in the guard and panel (H2), note in the window, 14 languages, docs; tests `tests/test_190_foreign_mods.py`
      ("What was built" below)
- [x] Adversary's findings 1-7 on `fc30320d` (verdict SHIP): fixed, `tests/test_190_adversary.py`, a negative control for each
      ("After the adversary" below)
- [ ] Live check on Goggles 3 (scenario below, "Live check of the build")
- [ ] Native speakers: 13 machine translations (list in "What was built")
- [ ] Not verified: everything under "Needs live goggles"; Visor, helmi-mod and wtfosG3 have no public source

## Short answer

**Not solved.** We know one vendor, tinkerglass, and stop beside it. Any other mod reads as DJI's own software: we
neither see it nor name it, and the problem report does not carry it. Four defects are proven by code today (H1-H4).

## 1. What we do today

| Case | Where | What the user sees |
|---|---|---|
| tinkerglass USB mode on (B-022) | `orchestrator/tinkerglass_guard.py` `present()`, before any adb or DUML | `GUARD_TEXT`: turn off "Start automatically at power-on" in its web app, power cycle |
| tinkerglass installed, session unclear (B-051, B-043) | `coexist_gate` (`orchestrator/deploy_goggles3.py:1306`) -> `tg_coexist.decide` | B3 "Analog FPV is installed, but this program cannot tell its state", or B1-B11 by state |
| tinkerglass gone, its process still in memory | `analog_in_memory` (`deploy_goggles3.py:1266`) | "Switch the goggles off and on, then press Check my goggles" |
| Analog panel: tinkerglass from its own page | `gui/analog.py:834` row `foreign`; `ours_reason` `other_tinkerglass` / `older_ours` from `analog_menu.py:530-553` | "tinkerglass from its own web app is on these goggles. Remove or pause it there first." |
| Analog kept on these goggles (`keep_goggles`) | `gui/analog.py` `keep_gate` | the picture asks before it pauses Analog FPV |
| Our own watchdog of another version | `decide` B8 | wait two minutes |
| Visor analog installed (B-012) | nowhere; closed as `not_bug` | the picture ends after about 5 s, "The connection to the goggles ended" |
| Any other mod's screen program | `UI_STATE` (`deploy_goggles3.py:1640`): maps with `natartos` = ours, `/vendor/tinkerglass` = foreign, **everything else = "stock"** | nothing; we stop it and start ours |
| Uninstall | `uninstall` (`deploy_goggles3.py:2690` ff.): `rm -rf /vendor/natartos` and our names in `/data/local/tmp` | "Receiver files removed" |

The analog package (`shramko-analog-fpv-link` 4595be6, `release/v0.6.1/menu/orchestrator/analog_menu.py`) tells apart
only tinkerglass installs. It has no check for Raven, the OpenDJI family, OpenG3 or a patched `gps.default.so`.

### Holes

- **H1, Raven gets advice that never helps (proven by code).** Raven carries its own copy of the tinkerglass runtime in
  `/vendor/raven` with a daemon that is also named `tgd` (raven 549c4bd `standalone/runtime/boot/boot.rc:18-24`,
  `standalone/contract/device.json`). `pidof tgd` in `TG_STATE` (`tg_coexist.py:48`) hits it, `/vendor/tinkerglass` is
  absent, so we say "Analog FPV may still run ... switch the goggles off and on". Raven starts again at every power-on:
  a loop without a way out, and the wrong name.
- **H2, the tinkerglass guard misses its next release (proven by code).** Its main branch changed the USB mode from
  bcdDevice `0x0540` (v0.4.0) to `0x0542` with another interface layout (tinkerglass dd24012 `contract/device.json:215`,
  `CHANGELOG.md:102-103`, unreleased). We compare with `0x0540` in `tinkerglass_guard.py:29`, `gui/analog.py:49`,
  `eyepiece-pc/tg_usb.py:28`. Windows still hits through the unchanged interface GUID when WinUSB is bound; Linux and
  macOS miss it and would send the ADB switch. `--tinkerglass` breaks with the new layout.
- **H3, our folder name is natartos' folder name (proven by code).** `/vendor/natartos` belongs to natartos (82f1a7d
  `deploy/inject.sh`), installed by toolya and g3-console. (a) We overwrite its loader and `inject.sh`; every mod the
  user enabled there is loaded into our session, because `inject.sh` preloads all of `mods/` with an `enabled/` mark.
  (b) Our Uninstall removes the user's natartos mods too, without a word. (c) From 21.12 tinkerglass' main **refuses to
  install while `/vendor/natartos` exists** (`host/core/src/other-mods.ts:77`; not in v0.4.0): our receiver stays there
  after Stop, so after its next release our users cannot install tinkerglass until they run our Uninstall, and the
  message there names "natartos", which they never installed.
- **H4, two screen programs at once (proven by code, effect not seen live).** Our `inject.sh` stops and kills the
  running `dji_glasses`. OpenG3's boot loop starts its own again after 1 s (OpenG3 d2660cd
  `goggles/scripts/openg3_boot.sh:96-118`); AnalG3N's boot script asks init to start DJI's own again
  (`installer/payload/odji_boot.sh:165-169`). Ours starts beside it. `inject.sh:33` then does `kill "$PID"` with the
  quoted output of `pidof`: with two pids that kills neither.
- **H5, "tinkerglass read as doubt".** In 13 logged decisions of the reports 8 were B3 with "SELinux unread" (6 without
  a session, 2 stale): the program refuses because the PC shell cannot read the state, not because something runs.
- **H6, the report is blind.** Diagnostics hold no foreign process, folder or preload, so B-012 could be closed only by
  the user's own words.

## 2. Vendors

Paths are on the goggles. "Boot" is what brings it back after a power-off. Licence from the LICENSE file.

### Goggles 3 (firmware 01.00.1600 unless said)

| Vendor (commit, licence) | Files | Boot | Processes, ports, USB | Own uninstaller, complete? |
|---|---|---|---|---|
| tinkerglass (dd24012, AGPL-3.0) and its mods analog (95fd2c1), pcdisplay (9663b6f), screencast (1fee502) | `/vendor/tinkerglass`, `/data/tinkerglass`, old `/data/vendor/tinkerglass` | saved command in `/cache/upgrade_test` -> `boot.rc` | `tgd`, `tg-usbd`, `analog_view`, `pcdisplay_bridge`; own USB mode; SELinux permissive while it runs | web app, "Uninstall…"; complete, settings kept unless purged (`tgd/install.c:676-725`) |
| Raven (549c4bd, no licence file) | `/vendor/raven`, `/data/raven`; also as a tinkerglass mod `twotoz_analog` | the same `/cache/upgrade_test` slot | `tgd` (its own), `rk_analogd`, `analog_view`; permissive through `/dev/mem` (`runtime/tgd/selinux.c`); no USB mode of its own | Raven menu, More > Uninstall Raven, or its flasher, Remove RAVEN, then restart (`standalone/README.md:20`, `README.md:51`); channel settings stay |
| AnalG3N (7122be1, GPL-3.0) | `/vendor/odji`, **`/vendor/lib64/gps.default.so` patched** (18 bytes, `installer.py:22,113-114`), `libodji_boot.so`, `/data/local/tmp/odji` | the GPS library loads `/vendor/odji/b.so` | `s2_sdr_daemon --daemon` from every boot (`odji_boot.sh:124`), a preloaded `dji_glasses` | `uninstall.bat`, `uninstall.sh`, `Uninstall_Analog_FPV.command`, or `/vendor/odji/uninstall.sh` (15-25); leaves `/data/local/tmp/odji`; copies its backup back without checking that the backup is DJI's |
| djAI (82a186d, MIT; fork of AnalG3N) | as AnalG3N | as AnalG3N | also `eyepiece_bridge` on **our port 42420** (`tools/eyepiece/eyepiece_start.sh:41`) | button "Uninstall  (100% stock)", then restart (`djai_installer.py:567`) |
| OpenGoggles (938a80d, MIT; bundles AnalG3N) | as AnalG3N; older versions `/cache/upgrade_test/persist.sh` | GPS library (`app/analog_feature.py:143-150`) | as AnalG3N | its app runs the AnalG3N uninstaller (`analog_feature.py:366-392`); exact button not seen |
| OpenG3 (d2660cd, AGPL-3.0) | `/vendor/openg3`, `/data/openg3`, **`gps.default.so` patched**, `/data/.openg3_*`, `/data/local/tmp/openg3_*`, `/data/local/tmp/mod_*.so`, `/vendor/custom/extern_bitmap` | GPS library -> `openg3_boot.sh` | preloaded `dji_glasses` with a respawn loop; permissive through `busybox devmem` | button "Uninstall, clean & reboot" (`src/main.rs:468`); checks the restored library by SHA-256 (`install.rs:454-478`) |
| natartos + toolya (82f1a7d, 62ad6ab, AGPL-3.0) | `/vendor/natartos`, `/vendor/lib64/natartos_loader.so`, `/vendor/etc/init/persist_adb.rc`, `dji_glasses_custom.rc`, `precompiled_sepolicy`, `/data/.natartos_*`, `/data/local/tmp/fb_*`, `natartos*` | an init file | `inject.sh`, `fb_receiver`; permissive through devmem | toolya web page, "Uninstall" (`web/app.html:380`), then reboot; leaves files in `/data/local/tmp` (`cli/src/natartos.rs:1230-1262`) |
| dji-goggles3-pc-display (e8afdfc, MIT) and g3-console (47f5871, licence not checked) | natartos' files | none seen | `eyepiece_bridge` on **our port 42420** | none of their own: toolya |
| goggles3-analog-sdr (b47ab3c, AGPL-3.0) | `/data/local/tmp/odji`, `/cache/upgrade_test/persist.sh` | the `/cache/upgrade_test` slot | `s2_sdr_fpvd`, a preloaded `dji_glasses` | `build/release/uninstall.sh`, not read in full |
| Second Sight (1501b41, MIT) | **`gps.default.so` replaced**, `gps.default.stock.so`, `/vendor/g3_sd_boot`, `/data/.g3_sd_boot_disabled` | GPS library; boots another system from an SD card | none in DJI's system | command `uninstall-autoboot` (`cli.py:329`) |
| g3ar (fafe9e5, MIT) | `/data/local/tmp/g3ar`, `/mnt/*.bin` | none | `g3ar`, a preloaded `dji_glasses`, stops `dji_arhome`; port 5800; permissive | power-off |
| free-visor (8ec6c49, GPL-3.0) | `/data/local/tmp/odji`, `s2_sdr_daemon`, `odji_canvas_tx` | none seen | as named | none seen; power-off ends it |
| Visor (closed) | **not known**, no public source | not known | not known | only in its own app |
| helmi-mod, wtfosG3 / ThirdParty | known only from tinkerglass' list (`other-mods.ts:76-110`): `/data/helmi`, `/vendor/helmi*`; `/vendor/thirdparty`, `/vendor/wtfos`, `/data/thirdparty`, `ro.boot.init_rc` in `/vendor/default.prop` | as listed | `helmid`; `pluginloaderd` | not known; no public repository found by two searches |

### Goggles N3 (01.00.0900) and OpenDJI

| Vendor | Files | Boot | Notes |
|---|---|---|---|
| OpenDJI (cd3c3d1, MIT): Goggles 3, N3, 2 | `/vendor/libodji_loader.so`, `/vendor/mod_*.so`, `/data/local/tmp/odji`; N3 root `/data/dji/boot-adb.sh`, `/data/dji/usb_adb.sh`, names in `/blackbox/system/sys_perf` | opt-in block in `/data/dji/boot-adb.sh` (`mods/device/odji_agent.sh:9-20`) | `s2_sdr_daemon`, preloaded `dji_glasses`, no respawn. Removal by command line only: `odji_ctl.py uninstall` and `uninstall-persist` |
| OpenN3Display (a5dc3e0, GPL-3.0) | `/vendor/mod_n3_menu.so`, `/vendor/odji_*`, `/data/dji/analog`, `/data/dji/on_boot.sh`, `/cache/upgrade_test/persist.sh` | the `/cache/upgrade_test` slot | `n3_video0_rx` on **5572**, the same name and port as our N3 test path. "Uninstall" removes everything and verifies (`analog.py:786-960`): the best one read |
| analog-n3 (1a701a8, GPL-3.0) | as AnalG3N, `gps.default.so` patched | GPS library | removed on its web page |
| E420Z N3 app (818de4d, AGPL-3.0) | `/vendor` mods, `/data/local/tmp` | not read in full | port 4444, 5573; "full revert" in its Mods page |
| HaloG3N (tchomes) | no public repository under that name or owner | | known only as a source credited by AnalG3N |

### Goggles 2, Integra

goggles-bridge / gbridge (8b54eeb, GPL-3.0), goggles-cast (b65fcaf) and dji-goggles-bridge (72c5f1d) write nothing to
the goggles that we could find: no adb, no `/data`, no `/vendor`. GxVRX (d75dd43, no licence file) leaves one file,
`/data/enable_uvc`, that keeps root ADB on after a reboot; its button "Return to stock mode" removes it
(`index.html:102-103`). OpenG2 (unRealityWorks 30a3668, MIT) keeps root ADB; its uninstall was not found. pigeon-view
(4e952b3, AGPL-3.0) installs natartos' files and our port 42420 on Goggles 2 (`scripts/pigeon_deploy.sh:19-22`); its stop
leaves the files. unfair-vision: no repository found under that name.

### Three things all of them share

1. **`/vendor/lib64/gps.default.so`** is the boot hook of six projects. DJI's file on 01.00.1600 has SHA-256
   `57a7043d91e83775ac792c641e122f5cfc61703ce01225d068bc6d34dda79cfe`, given independently by OpenG3 (`install.rs:302`)
   and Second Sight (`autoboot.py:4`). One hash tells "some mod starts at power-on". Not yet compared on our goggles.
2. **One slot, `/cache/upgrade_test`**, for tinkerglass, Raven, OpenN3Display, goggles3-analog-sdr and old OpenGoggles.
   tinkerglass leaves a foreign command alone (`tgd/boot.c:235-273`), so our analog's Keep can install and then not
   start at power-on (likely; not tried).
3. **`dji_glasses` started again with a preload.** Only one program can own the screen.

## 3. Conflicts with us

| Beside us | What breaks | Evidence |
|---|---|---|
| Raven | the picture never starts, wrong advice (H1); the same VIDEO0 plane | proven by code |
| tinkerglass after its next release | guard blind on Linux and macOS, `--tinkerglass` broken (H2); its install refused because of our folder (H3c) | proven by code |
| natartos / toolya, g3-console, pc-display | shared folder, loader, port, process name; our Uninstall deletes theirs (H3) | proven by code |
| OpenG3 | second screen program 1 s after ours (H4) | proven by code; what the eye sees: likely the menu over the picture or flicker |
| AnalG3N, djAI, OpenGoggles, analog-n3 | DJI's screen program started beside ours (H4); djAI's own PC screen shares port 42420, and our `pkill eyepiece_bridge` ends it | proven by code |
| OpenDJI, free-visor, g3ar, goggles3-analog-sdr | we end their screen program, it stays off until started again; analog running at the same time holds the radio and the processor | first part proven by code, second likely |
| Any mod that needs SELinux permissive | our stop sets it back to enforcing; only tinkerglass is exempt (rule E) | likely |
| Visor | one report (its author says after about 5 s): the goggles stopped answering over ADB while the picture ran, and setup had to start again | unknown cause |
| goggles-bridge, goggles-cast | nothing on the goggles; only two programs on one USB device | proven by code |
| GxVRX, OpenG2 | another USB composition while root ADB stays on; may confuse our Goggles 2 / Integra check | unknown |

**Can leftovers explain lag?** Not shown, not excluded. By code an AnalG3N-family install runs `s2_sdr_daemon` from
every boot, and analog left on costs processor time; nobody has measured how much. In 251 reports of the program 15
complain about lag or stutter; 1 of them names another mod (Visor). 14 of them carry receiver counters: 0-3 % of
pictures dropped, median of all 55 reports with counters 1.2 %. Among the six highest shares (12-45 %) one is the Visor
report (24 %), but another report that names Visor has 0 % of 32 124, so the counter does not identify a mod. The report
does not record foreign processes (H6), therefore only stage 1 can answer this.

Reports (counts only): text names tinkerglass 28, Visor in 2 as a mod on the goggles, natartos/toolya, OpenDJI, Raven,
OpenG3, AnalG3N, djAI 0. "These goggles run tinkerglass" 17, B3 text 7. Zero means "not recorded", not "not there".

## 4. Design

Fixed limits: nothing changes without a clear yes for that exact action; the vendor's own uninstaller is the first
advice, with program and button; we delete a vendor's files only for a version whose whole footprint is known by hash,
after a copy on the PC and with a tested way back, never by pattern; no `/system`, no `setprop` or `setenforce` by hand;
an unknown thing is only shown and reported.

### 4.1 Scan

`orchestrator/foreign_mods.py`: `probe_command(data)`, `parse(text)`, `classify(parsed, data)`. One read-only adb shell
command, sent once per run in `coexist_gate` right after `TG_STATE` and before every write, for deploy, uninstall and
the panel's Check. Built from the data file:

- `[ -e path ]` for each known path; `ls -1 /vendor /vendor/etc/init`; `ls -1 /vendor/lib64` filtered to names in the data
- `sha256sum /vendor/lib64/gps.default.so`; first 300 bytes of `/cache/upgrade_test/UP_INFO_BLK_UP_TEST_SAVED_CMD`
- for each `dji_glasses`: pid, parent pid and the `/vendor` and `/data` libraries in its maps; `pidof` of known names
- last line `mods_check=done`; every path answer is `yes`, `no` or `unread` (a refusal by the goggles is never "no")

No `tr` on `/proc` (it can spin forever, `deploy_goggles3.py:1602`); own shell excluded as `UI_STATE` does. Under
enforcing the PC sees no foreign process: then the files decide and the process part says `unread`. Timeout 10 s;
failure = one log line and today's path. Expected cost: one adb round trip and one hash of a small file; to be measured.
Integra and Goggles 2 have no adb in our path: no scan there.

### 4.2 Data file `orchestrator/foreign_mods.json`

A new vendor is one entry plus one recorded answer for the tests. Shape:

```json
{"schema": 1,
 "stock": {"/vendor/lib64/gps.default.so": {"01.00.1600": ["57a7043d...cfe"]}},
 "mods": [{
   "id": "openg3", "name": "OpenG3", "models": ["zv902"],
   "source": {"repo": "LeZed97/OpenG3", "commit": "d2660cd", "licence": "AGPL-3.0"},
   "installed": ["/vendor/openg3"],
   "leftovers": ["/data/openg3", "/data/.openg3_disabled", "/data/local/tmp/openg3_inject.sh"],
   "processes": [], "maps": ["openg3_loader.so"], "trigger": [], "boot": "gps",
   "policy": "note",
   "remove": {"program": "OpenG3", "button": "Uninstall, clean & reboot", "then": ""},
   "footprints": {}}]}
```

`installed` = it can run; `leftovers` = what its own uninstaller leaves, harmless. `policy` = `go`, `note` or `stop`.
Shared folders need a discriminator: `/vendor/odji` is AnalG3N, djAI, OpenGoggles or analog-n3 (`/vendor/odji/VERSION`
may tell; not verified), so the entry is one family, "AnalG3N or a program based on it". `/vendor/natartos` with only our
files, compared by our own SHA-256 list, is ours; any other name in it is natartos'. tinkerglass' list
(`other-mods.ts`, AGPL-3.0-or-later) can be reused with a line in `THIRD_PARTY.md`.

### 4.3 States and texts

`{name}`, `{program}`, `{button}` come from the data file; no path is shown to the user, paths go to the log.

| State | Picture | Text |
|---|---|---|
| clean, or only ours | go on | none |
| leftovers only | go on | "Some files of {name} are still on the goggles. They do nothing and can stay." (log and Report only) |
| installed, `note` | go on | "{name} is installed on these goggles. It can disturb the PC screen. If the picture flickers or stops, remove {name}: open {program} and press \"{button}\", then switch the goggles off and on." |
| installed, `stop` | stop before any write | "{name} is running on these goggles, and only one program can use their screen. Open {program} and press \"{button}\", switch the goggles off and on, then press Start again. Nothing was changed." |
| tinkerglass | as today | today's texts |
| boot file changed, nobody known | go on | "Something this program does not know starts on these goggles at power-on. Nothing was changed. If the picture is not right, press \"Report a problem\": the report names it for us." |
| unread | go on | none; one log line |
| picture ended under 60 s, or the link dropped twice, with a mod found | today's stop | add: "{name} on the goggles may be the reason." plus the removal sentence |
| natartos' own mods at Uninstall | ask first | "The goggles also have {n} natartos mods that this program did not install. Remove only our files, or all of them?" Default: only ours |

Why `note` first: people may stream today beside an idle AnalG3N; a stop without a live check would break what works.
Raven is the exception: today it is stopped anyway, so it gets `stop` with the right name and button.

### 4.4 Problem report

One line in the run log and one diagnostics field:
`mods: openg3 installed boot=gps ui=foreign | leftovers natartos | gps=changed | trigger=none | proc=unread`. Only ids from
the data file; unknown items as the kind and the bare name, at most 5, each cut to 40 characters and passed through the
report's masking; never a serial, a user path or file contents. The site's parser accepts unknown fields: to check.

### 4.5 Removal by us (last stage)

Offered only when every file of the vendor's version matches `footprints[version]` and nothing else lies in its
folders. Steps: person's yes naming the program; copy every file and DJI's boot library to
`%LOCALAPPDATA%\ShramkoGogglesLink\mods-backup\<date>` with SHA-256; refuse on any difference; boot hook first, then
files; read back; `gps.default.so` must equal the stock hash or the copy goes back at once; "Put it back" stays offered.
A vendor whose uninstaller is good (OpenN3Display, OpenG3, tinkerglass, Raven) never needs this. The first real
candidate is the AnalG3N family, because its uninstaller trusts an unchecked backup. A wrong `gps.default.so` is the one
way here to hurt a boot: without a live rehearsal on our Goggles 3 this stage is not shipped.

### 4.6 Tests

`tests/fake_adb.py` `FakeAdb(handlers=...)` answers the probe from `tests/data/foreign_mods/<id>.txt`. Cases: clean; each
vendor; leftovers; two vendors; unknown boot library; `unread`; cut answer without the end marker; own shell not
matched; probe text has no writing verb (as `test_end_state_commands_read_only.py`); no `stop` text before a write is
missed (writes counted in the fake); Raven no longer gives `ANALOG_IN_MEMORY_TEXT`; `0x0542` caught on all three
platforms; every entry has program, button and source; window texts in 8 languages.

## 5. Build stages

| Stage | What | Files | Risk |
|---|---|---|---|
| **1. See, name, advise, report** | data file, probe, classify, `note` texts, report line, Raven's right name (H1), `0x0542` in the guard and panel (H2); no write to the goggles | about 12 code and text files (`foreign_mods.py`, `.json`, `deploy_goggles3.py`, `tinkerglass_guard.py`, `gui/analog.py`, `mac-app/backend/gl_analog.py`, `gui/stream.py`, report builder, 2 packaging specs, `THIRD_PARTY.md`, `docs/warnings.md`), 8 language files, 3 test files with fixtures | low: read-only, today's path on any failure |
| 2. Our own folder (H3) | Uninstall asks before it removes natartos' mods; deploy loads only our mods; later our own folder name instead of `/vendor/natartos`, with a move | about 6, plus `inject.sh` and the watchdog; native strings may need a receiver build | medium: goggles-side files, own safety review and G8 |
| 3. Stop where proven, screen fight (H4) | `stop` for vendors confirmed live; `inject.sh` kills every pid; a second `dji_glasses` during the run named at once | about 5 | medium: can refuse people who stream today; needs stage 1 numbers |
| 4. `--tinkerglass` on the new USB layout | link protocol 2 | about 4 | medium: depends on their release |
| 5. Removal by us | section 4.5, one family | about 8 | high: live rehearsal first |

Analog repository (other sessions own it): before Keep, check the `/cache/upgrade_test` command and Raven, and use the
same data file.

### Needs live goggles

- **Goggles 3 (01.00.1600):** `sha256sum` of our stock `gps.default.so`; time and answer of the probe, permissive and
  enforcing; what is readable in `/data` and `/cache` from the PC shell; H4 with OpenG3 and with AnalG3N (install, start
  our picture, film, remove with their button); processor load of `s2_sdr_daemon` idle and with analog on, with our
  frame counters; Raven beside us; leftovers after each uninstaller. Installing vendors' mods is the owner's decision.
- **Integra:** only that no other project's footprint reaches it in our path; no adb, nothing to scan.
- **N3, Goggles 2:** not owned. Fixtures from source only, texts `note` at most, checks through people's reports.

## What was built (187-foreign-mods, 23.12.2026)

Decisions of the build, where the design left a choice:

- **The scan runs after the first picture**, in its own thread (`foreign_mods.beside` from `on_picture`), once per run of the
  program; without a complete answer it is tried again at the next picture, at most 3 times. Before the picture it would
  hold the start and, under enforcing, see no foreign process. A start does nothing new before the picture.
- **After a failed setup** (goggles still there) it is waited for, at most 6 s, before the run ends: then the note is in the
  window's error card and in the report. `deadman.PROGRESS_S` is 45 s, so the keep-alive is not touched.
- **Limit 5 s** (`SCAN_LIMIT_S`): adb's own timeout, plus 1 s in which the thread is left behind. It is an estimate: the one
  read-only command of the same kind (`read_health`) has 2 s. The live check gives the real time.
- **Raven (H1):** the refusal stays where it was; only where `coexist_gate` already refuses with "analog in memory" it asks the scan
  once, and names Raven when `/vendor/raven` is there and the running `tgd` is not known to be another's. Any doubt: today's text.
- **Never evidence:** `/data/.natartos_*`, `/data/local/tmp/natartos*`, `fb_*` (our receiver writes them too) and
  `/data/local/tmp/odji` (five projects and our own analog packages write it; the analog lead's note of 23.12.2026).
- **Stock boot library:** the hash comes from two vendors, not from our goggles (`checked_on_goggles: false`), so a changed library is only
  in the log line (`gps=other:<12 hex>`), nobody is told anything.
- **USB mode `0x0541`** was added beside `0x0542`: our analog package v0.6.1 carries that tinkerglass build. `eyepiece-pc/tg_usb.py`
  (`--tinkerglass`) still knows `0x0540` only: its bridge was not checked against the newer versions (stage 4).
- **Uninstall:** `natartos_loader.so` and `mod_eyepiece.so` of ours stay when other mods lie beside them and the start file still names
  them: a start file without its library stops the goggles' screen program until the next power-on.
- **Where:** Windows launcher and window, Mac app (`gl_session.py`: the note is a warning in its log). The command-line launchers of
  Linux and macOS have no scan; they get the guard and Raven's name.
- **Integra, Goggles 2, N3:** no scan (no adb there). Two N3 entries are in the data file and are never asked on a Goggles 3.

NEEDS NATIVE CHECK: `home.foreign_mod`, `home.foreign_running`, `home.foreign_how_button`, `home.foreign_how_file`,
`home.foreign_how_page`, `home.foreign_how_own`, `py.stream.raven_running` in cs, de, fr, hu, id, it, nl, pl, pt-BR, ru, tr, uk, zh-Hans.

Known limits: a mod nobody described (Visor) is seen only as a number in `vendor+` or `tmp+`; "Uninstall…" of tinkerglass is not shown (its own texts
handle it); the note is not shown for leftovers.

### After the adversary (23.12.2026)

1. "Installed" is only what runs or starts by itself. A loader that a mod's own remover leaves (`/vendor/libodji_loader.so`,
   `/vendor/lib64/natartos_loader.so`) is a leftover: log line only. Inside the goggles' screen program (`maps` in the data file) it is "running".
   Owner's law: nobody is asked to type a command. Kinds of the way out: button, file (double click), page (the project's web page), own.
2. The goggles compare the names in `/vendor` and `/data/local/tmp` with the known ones and send back a count of the others. The log line has
   ids, words and process names of the data file only.
3. An empty folder of another program in `/vendor/natartos` is no failure: our files gone = removed, one line names the folder.
4. "Removed" needs an answered check (end mark, asked up to 3 times); else `UNINSTALL_UNCHECKED`. A hash that cannot be read is no answer.
5. `packaging/macos/ShramkoGogglesLink-mac.spec` carries `foreign_mods.json`.
6. natartos' own loader, overlay or menu under our names keep the start file too (its bytes are the same as ours). Uninstall beside natartos says that its mods need to be installed again with toolya: our menu and overlay had taken the place of its own.
7. No name of a file is in the answer, so a line break in one cannot pose as a section; a section twice or out of order is no answer.

Checks run on 23.12.2026 before the adversary (no goggles): `tests/test_190_foreign_mods.py` and `tests/test_190_receiver_files.py`; negative control on origin/main
NEG OK for H3b (16 failed) and for stage 1 (12 failed); every test file that names a changed module (351 files) in groups; gates G1, G3, G5, G6, LINKS
pass. Three community board failures seen on the way were main's own and are gone with the merge of origin/main (#445).
Not run: G2, G4 as a whole, browser regressions (the lead).

## Live check of the build

Goggles 3 with the lock of the lead, our program not running, no foreign mod installed. Nothing here writes, except step 5.
Log each output to a file. The scan alone, from the root of the branch:

    python -X utf8 -c "import sys; sys.path.insert(0,'orchestrator'); import deploy_goggles3 as d, foreign_mods as f; a=d.Adb(d.find_adb()); print(bool(a.find_goggles())); [f.scan(a, log=print) for _ in range(5)]"

1. **Enforcing** (service mode on, before our first start since power-on; `getenforce` says Enforcing): run the scan 5 times. Write down the
   times and `unread`. Expected: `mods: none found`, `vendor+ 0` and `tmp+ 0` (or `unread`). Pass: every run under 2.5 s.
2. **Permissive** (picture running): the same 5 runs in a second window, then stop. Expected: `unread 0`, `gps=` readable, `screen programs=1`.
   Pass: every run under 2.5 s, no new `lost`/`dropped` jump in our 3 s line during the runs compared with the minute before.
   A run over 2.5 s: raise nothing, find the slow part (`time` on each section) first.
3. `adb shell sha256sum /vendor/lib64/gps.default.so` and `adb shell getprop ro.build.display.id`. Compare with
   `57a7043d91e83775ac792c641e122f5cfc61703ce01225d068bc6d34dda79cfe` (vendors' word for 01.00.1600). Equal: set `checked_on_goggles` to `true`
   in `foreign_mods.json`; other: write the value under our firmware. Then a note for a changed library can be decided (stage 2).
   Also `adb shell ls -1 /vendor`: when `vendor+` is not 0 on stock goggles, the names `VENDOR_USUAL` lacks go into it.
   Also `adb shell "echo openg3 | grep -a -o -E 'openg3'"`: if the goggles' grep knows no `-a` or `-o`, the words in `gps=` and `start=` stay
   empty (nothing else depends on them).
4. **First picture:** three starts of this branch and three of origin/main; the time from "Service mode is on" to "picture confirmed" in the run
   logs must not differ beyond their own spread. The line `mods:` stands after `picture confirmed` in each log, once per run.
5. **Uninstall on our own goggles** (the normal `--uninstall`):
   a. after a normal install: `/vendor/natartos` is gone, "Receiver files removed" as before, `/vendor` is `ro`, `getenforce` Enforcing;
   b. install again, then put one empty file `/vendor/natartos/mods/zz_test.so` beside ours (this one write is the test's own; `remount,rw`,
      `touch`, `remount,ro`), uninstall: the line names what stayed, the loader and start file stay as described above, a power cycle shows DJI's own
      screen; remove the test file, uninstall again: the folder is gone;
   c. goggles with a development build of the bridge (unknown hash): that file stays and is named; copy its hash, remove it by hand.
6. With a foreign mod: only after the owner's decision to install one (design, "Needs live goggles"). Until then the notes are proven against
   the vendors' sources and the fake device only.

## Cost notes

- Adversary round: most time went into waiting for related tests in one process (12 min for 148 files, `test_fix_tmp_order*` 7 min); a list
  "changed module -> its 5-10 test files" in `docs/agent-map.md` would have made the runs short.
- Build: most turns went into reading `deploy_goggles3.py`, the launcher and the window in many small slices, and one command that waited on
  its own stdin (5 replies). A map row "where a line of the launcher becomes a notice in the window, with its 5 files and 14 languages"
  in `docs/agent-map.md` would have saved about 6 replies.

- Most turns went into the vendor footprints: 38 clones, then a grep script per clone. tinkerglass' `host/core/src/other-mods.ts`
  already lists natartos, OpenDJI, helmi-mod and wtfosG3 with severities: reading it first would have saved about 4 replies.
