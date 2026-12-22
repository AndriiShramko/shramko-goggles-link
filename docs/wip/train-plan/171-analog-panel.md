# 1.7.1: the Analog FPV panel and the first screen (spec r3, no code)

> **Superseded order (17.12.2026, T17-4):** the "Try first" order of the cards below is cancelled by the owner's
> decision of 17.12: Keep (permanent install) is the first offer, Try follows as the choice for people who are not
> sure yet. Branch `wip/180-keep-default`, lane [180-keep](../180-keep.md). Read every "Try first" in this spec as
> "Keep first".

Why: the owner, 13.12.2026 ~13:40 UTC: the 1.7.0 Analog FPV button opens a pile of GitHub buttons; people should read
it here, press one button to switch analog on with the newest colour version, a new analog version must arrive without
a new Goggles Link release, and non-programmers are taught to join. ~14:10 UTC: colour was already checked on
01.00.1400, which is the past ("somewhere down there"); 01.00.1600 with the newest version comes first; install and
activate right from the program, no site, no manual download. And: the first screen says "connect Goggles 3".
Package side: contract 1, vault note "Shramko Goggles Link — аналог в программе, канал версий (договор 13.12)" ("the
contract"), incl. its ~15:00 section on tinkerglass' USB mode. r3 settles two reviews of r2 (log at the end). Read for r3
(main 6a992f8): `service_mode.py` 68-100, `tinkerglass_guard.py`, `gui/host.py` 715-735, `shramko_goggles_link.py`
2231-2250, `feedback.py` (ENDPOINT, WireAdb), `gui/report.py`, `gui/update.py`, `deploy_goggles3.py` 899, `packaging/`;
gh: analog releases (newest v0.5.0-alpha; v0.5.1 and the `channel` branch not published 13.12).
**Against `171-tasks.md`:** the signed channel (A0) replaces #301, #344, #299. 01.00.1600 with v0.5.x (`menu-cli/1`) is
the main path, Try and Keep from the program. 01.00.1400 stands below in every text; its colour package today is v0.4.2
`oneclick/1`, which this program does not start (A0 "Startable") until a `menu-cli/1` wrapper exists (A8 q2). #301
fails: `releases/latest` skips pre-releases and any fetch error falls back to pinned v0.3.1; #299's pin is the opposite
of the goal; #344's copy of the analog logic and its tinkerglass zip go. Part B (first screen) is its own small lane.

## A0. The channel, the package, the runner

Where: `analog-channel.json` + `.sig`, branch `channel` of `AndriiShramko/shramko-analog-fpv-link`, from
raw.githubusercontent.com, else cdn.jsdelivr.net. The copy built into a release shows texts only, never authorises a
download or a run. A new analog version needs no Goggles Link release. Checks in order; the serial is stored only after all pass:
1. Bytes: Ed25519 over `b"shramko-analog-channel/1\n" + the bytes as downloaded`, keys `mainpc-2026-12`, `laptop-2026-12`
   (hex in the contract). An entry offering `permanent` needs the mainpc signature (A8 q11). New key set = new `contract`.
2. JSON: no BOM; duplicate keys (`object_pairs_hook`) and NaN/Infinity (`parse_constant`) rejected.
3. `type` == "shramko-analog-channel"; `contract` known (1); fields typed; texts capped (headline 120, status 300,
   limits 6 x 200), shown as textContent only; `notes_url` only under the analog repo.
4. `serial`: integer, at most 10 digits. Higher: used. Equal: only if byte-identical to the stored file. Lower: rejected, cache used.
Keys `{ro.product.device}/{ro.build.version.incremental}`: `e3t_zv902/38460` (01.00.1600), `e3t_zv902/32055` (01.00.1400)
(the contract keys by incremental only: A8 q1). Each has `versions[]`; an entry: version, `status`, `modes`, `zip_url`,
size, sha256, `entry` {kind, path, protocol}, `adb_version`, `writes`, `notes_url`, texts (headline, status, limits,
`fw_name`, `use` steps, per-mode `changes`), optional `remove_with` (sha256), optional `needs_channel`.
- `status`: `recommended` (the first is the main card), `test`/`old` (Other versions, labelled), `withdrawn` (hidden). A
  sha256 once seen withdrawn joins a per-PC sticky set: never try or install again (a re-release is a new sha256).
  Install needs a channel validated online in the last 24 h; Try may use the cache.
- Package: `zip_url` under `https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/download/`; the download
  stops at size + 1 bytes; size and sha256 before unzip. Members refused: `..`, absolute, drive-relative, `:` or `\`,
  trailing dot or space, reserved names (CON, NUL, COM1...), case-folded duplicates, symlinks; total over 10 x size.
  Unpack to `<sha>.partial`, write a per-file sha256 list, rename; the list is checked before every run (mismatch:
  re-extract from the kept zip). A package that ever ran `install` is never deleted.
- **Startable** only when all hold: `entry.kind` "python" and `protocol` "menu-cli/1"; `adb_version` equals the bundled
  adb; `permanent` only for keys in the built-in allowlist (today `e3t_zv902/38460`); `writes` inside the built-in list
  (`/vendor/tinkerglass`, `/data/tinkerglass`, `/data/local/tmp`, the two named files in `/cache/upgrade_test`), none in
  the deny list (`/system`, `/dev/block`, bootloader, radio, reboot). Anything else (today the 1400 `oneclick/1` entry,
  any `powershell` kind) is listed with its texts, no Start. Widening a list = a Goggles Link release + this review.
**Runner.** The program's own exe in a hidden mode `--analog-run <pkg dir> <verb> ...`: no window (CREATE_NO_WINDOW |
CREATE_NEW_PROCESS_GROUP | CREATE_BREAKAWAY_FROM_JOB); isolated `sys.path` = the verified package folder + the bundled
standard library (A8 q8); stdout and stderr to `run.log` in the run folder, never a pipe; the panel tails it. No user
Python, no PowerShell fallback, nothing downloaded but the zip. Every verb gets `--json --adb <data>/tools/adb-<ver>/adb.exe`
(a copy: `_MEIPASS` goes at exit), `--transport-id N --expect-device e3t_zv902 --expect-incremental 38460` (re-read by the
package before its first write), env `ANALOG_LOCK`; `--accept-risk` only after the consent box. Verbs: status, try, end,
install, remove, boot-on, boot-off, usb-off, usb-on. **Write verbs** (the last six): no Cancel, the window waits,
SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED) and ShutdownBlockReasonCreate until the end.
**Restored** only when all hold: exit 0; the last stdout line is JSON with this `contract`, `protocol` and `verb`, `ok`
true, `state` in the verb's expected set (end, remove, boot-off: stock or not-started); an immediate `status --json`
agrees. Anything else is "not restored". A `result.wrote` path outside `writes` gives "not as declared".
**Stop** only through the package: the panel writes `stop.request` in the run folder; the run polls it and exits by
itself (A8 q6). Never terminate, kill, taskkill or os.kill; never a second stop process; `end` starts only after `try`
exited. No timeout kill, ever. **Journal** `{pid, create time, verb, run dir}` while a run lives: `_stop_bundled_adb` and
every `adb kill-server` are skipped (host.py exit path); a restarted program says "An analog step is still running", no adb.
Goggles Link **keeps** checks, cache, consent, the state machine, the firmware read, Stop/Remove, restore on window
close, the DJI Assistant 2 refusal; **drops** #344's `analog_menu` code and tinkerglass zip, #301's v0.3.1 pin and its
bash/`-StopOnly` stop, #299's pin, the 5 GitHub doors. (+) one copy of the analog logic, same-day versions. (-) the panel
shows only what the package prints; the safety review spans two repos.

## A1. The panel, top to bottom (exact English; `{x}` comes from the channel or the goggles)

1. Chip "`{version}` · alpha · bench only" (recommended for the firmware read; before: the newest recommended).
2. Title "Analog FPV in your DJI goggles".
3. "Your goggles' own radio shows a live picture from an analog 5.8 GHz drone. No extra receiver. Free and open source,
   made with our sister project Shramko Analog FPV Link and tinkerglass." Colour or black and white: the headline says.
4. "Your goggles" with Check my goggles (A2); after the check: "DJI Goggles 3, firmware `{fw_name}`."
5. What's new: headline, status, limits. The first screen's Analog FPV button gets a "New: `{version}`" badge for a
   recommended version this PC has not shown yet.
6. "Before you start" (built in; the channel may add lines), directly above the cards:
   - "Bench only, props off. Never fly with it: the picture can freeze or stop at any moment, and nobody has measured the delay."
   - "Works only on the goggles and firmware this panel names. This program never changes your firmware."
   - "Close DJI Assistant 2 first (it may be only an icon next to the clock). Never start this while the goggles update."
   - "Keep the USB cable in until this window says Running or Done." (A8 q10)
   - "Your risk, no warranty, and it may affect your DJI warranty. Not made or supported by DJI."
7. Cards (startable entries, modes A2 allows): title, what it does, "What changes on the goggles:" (the entry's plain
   `changes`), fold "Show the exact files and settings" (`writes`, the security setting), how to undo, consent, button.
   - **Try it: gone after power-off** (first). What: channel text, fallback "ANALOG appears in the goggles' menu until you
     switch them off." Undo: "Press Stop analog, or switch the goggles off and on." Consent: "I understand: bench only, at
     my own risk, and I know how to stop it." Button "Start analog". `needs_channel` adds "Your drone's video channel:
     [Band] [Channel]. This version shows only this channel; set the same on your drone."
   - **Keep it: stays after power-off** (allowlisted keys). Changes: "Analog files are added to the goggles and their
     start-up is told to start ANALOG. First this window saves a copy of the start-up files, on the goggles and on this
     PC (`{path}`), so Remove can put them back exactly. One security setting of the goggles' system stays relaxed at
     every power-on while it is installed. Nothing in DJI's firmware, radio or bootloader is changed." "Before any DJI
     firmware update, press Remove here first." Undo: "Remove, here in this window, then switch the goggles off and on."
     Fold "If something goes wrong": "If the goggles do not start normally after an install: connect them, open Analog FPV
     and press Check my goggles. Remove puts the start-up files back from the copy on this PC. Not tried yet: holding BACK
     at power-on to skip ANALOG. Tested so far on one pair of goggles." Above Install: "Battery at least half full. A
     battery that dies during the install is the one case not tested yet." Consent: "I understand: it writes to my
     goggles, stays after power-off, and I know how to remove it." Button "Install".
   - Older firmware (today 01.00.1400), always below: the version's texts. Not startable: "Start for this firmware
     arrives with the next analog update." Startable: Try only, with the channel's line, e.g. "On `{fw_name}` analog runs
     only while this PC is connected and this window is open. Updating the firmware is your choice, in DJI's own app."
8. "Using it" (after Running or Installed; the `use` steps). Fallback: "Props off, drone on the bench. 1) Power the
   analog drone. 2) Pick ANALOG in the goggles' menu. 3) Pick the band and channel of your drone's video transmitter.
   4) Back to digital: pick your DJI air unit in the same menu."
9. "Other versions" (closed): before the check "Check your goggles to see the versions for your firmware."; after it,
   only that firmware's `test`/`old` entries, Try only.
10. Status line (A3). After every Stop, Install or Remove: "Did you see your drone's picture? [Yes, clear] [Yes, with
    problems] [No]", each opening the report form filled (A4).
11. "Read the full disclaimer" opens the text inside the panel. 12. "Help make it better, no coding needed" (A4).
13. "More on GitHub" (`notes_url`, else the analog repo), the only link out. Small print: "Unofficial. AGPL-3.0.
    tinkerglass by Zuim, analog mod by MacieGx, based on toolya (toolya.dev) and natartos by grom-labs."
Rules: at most one primary button; exactly one external link; no text sends to a release or project page or asks to
download, unzip or use Git Bash; no "01.00." in built-in en strings (names come from the channel); no "SELinux",
"service mode" or a path outside the folds. Not a Goggles 3: items 1, 3, 6, 7, 8 hidden, the A2 line on top.

## A2. What the panel shows

| On USB | State | The panel says | Primary button |
|---|---|---|---|
| none | - | "Connect your goggles with the USB cable and switch them on." | none |
| 2+ (every 2CA3 node, unknown and REV_0540 too) | - | "Two goggles are connected. Keep only one on USB." | none |
| Goggles 3 | not read | "DJI Goggles 3 found. Check my goggles reads the firmware and whether analog is already on them, and downloads the analog files once (`{size}` MB). It changes nothing on the goggles." | Check my goggles |
| Goggles 3 | PC screen running | "The PC screen is using the goggles." | Stop the PC screen (the existing clean stop) |
| Goggles 3 | DJI Assistant 2 runs | "DJI Assistant 2 is open on this PC (maybe only as an icon next to the clock). Close it, then press Check again. This window never closes it for you." | Check again |
| any | live run journal | "An analog step is still running. Do not unplug the goggles." | none |
| Goggles 3 | not restored before | the A3 not-restored text; nothing new starts | Try the restore again |
| Goggles 3 | analog's USB mode at power-on (guard path) | "Analog starts on these goggles at power-on in a USB mode the PC screen cannot use. Let the PC screen work: ANALOG stays in the menu; then switch the goggles off and on." Remove | Let the PC screen work (`usb-off`) |
| Goggles 3 | main fw, nothing installed | both cards, Try first | Start analog (Install plain) |
| Goggles 3 | main fw, Try running | "Running until you switch the goggles off." + Using it | Stop analog |
| Goggles 3 | installed | "Installed: ANALOG `{version}`. Before any DJI firmware update, press Remove here first." Switch "Start ANALOG when the goggles switch on: On / Off (from the next power-on)", Remove | none |
| Goggles 3 | installed, newer recommended | "Installed: ANALOG `{old}`. A newer version is ready: `{new}`. `{headline}`" + Keep consent | Update to `{new}` |
| Goggles 3 | install or remove unfinished | "The last install (removal) did not finish. Remove puts the start-up files back from the saved copy." | Remove |
| Goggles 3 | removed, not yet off | "Removed. ANALOG stays in the goggles' menu until you switch them off. To install again: switch them off and on, then press Check my goggles." | none |
| Goggles 3 | installed version withdrawn | "The version on your goggles was withdrawn: `{reason}`. Remove it, switch the goggles off and on, then install `{version}`." | Remove (`remove_with` if given) |
| Goggles 3 | older fw, not startable | the version's texts; "Start for this firmware arrives with the next analog update." | none |
| Goggles 3 | older fw startable / running | Try card / "Picture on. Closing this window stops it and puts the goggles back." | Start analog / Stop analog |
| Goggles 3 | leftovers with our run marker | "Files from an earlier analog run of this window are still on the goggles. Clean up removes them and nothing else." | Clean up |
| Goggles 3 | foreign tinkerglass | "tinkerglass from its own web app is on these goggles. Remove or pause it there first." Try and Install refused | none |
| Goggles 3 | fw not in the channel | "Your goggles have firmware `{fw}`. Analog works on `{list, newest first}` for now. Tell us your firmware and we will look at it." Remove if installed | Tell us your firmware |
| Goggles 3 | known, nothing startable | "No version is ready for `{fw_name}` right now." | Tell us your firmware |
| any | contract newer | "This analog version needs a newer Shramko Goggles Link." | Update this program (opens its download page, `gui/update.py`) |
| any | channel failed a check | "The newest analog list could not be confirmed and was not used. A network filter can cause this; your goggles are fine. Using the list from `{date}`." | as the row |
| any | offline, cached | "Offline: using `{version}` from `{date}`. Keep needs the internet for a moment." | as the row, Try only |
| any | offline, nothing cached | "To set this up the first time, this PC needs the internet once (`{size}` MB)." | Try again |
| Integra, Goggles 2, N3 | - | "Analog FPV runs only on DJI Goggles 3 today. Nobody has tried it on the `{model}` yet, and we do not know if its radio can do it. Your goggles work with this program's PC screen." (N3: "Its research is open.") | Ask for analog on `{model}` (sends only your model and firmware) |
| other DJI | - | "This DJI device is not one analog supports." | none |

"Tell us your firmware", "Ask for analog" and "Send what I saw" open Report a problem: it posts to this program's site
(`feedback.ENDPOINT`), no account, optional contact box for an answer.
**Reading the goggles (one USB user at a time).**
1. Opening: USB list only (`classify_usb`, every 2CA3 node counted), the channel (network). No adb.
2. Check is refused while the PC screen, a panel run, a live journal or DJI Assistant 2 (process list) runs; the panel
   never closes another program (the quiet check that closes DJI Assistant 2 is not used).
3. It takes the session slot (the PC screen's Start then says "The analog panel is using the goggles") and the package's
   lock (`ANALOG_LOCK`, owner pid line); a lock held by a live pid: "Another analog window is using the goggles", no adb.
4. `tinkerglass_guard.present()` false: `service_mode.reach(...)` as Start uses. True: never `reach()`, never DUML; go on
   only if adb is already online (the contract: adb is there in that layout without DUML), else "not read".
5. One transport id (`-t`, as `tie_before_stop`); `model_gate` (`ro.product.device` == e3t_zv902), then
   `ro.build.version.incremental`, 10 s each; only `^\d+$` after stripping `\r\n` counts, else "not read", no Start.
6. Known key: the package is fetched and checked if needed, then `status --json`. Offline without it: "not known".
7. Slot and lock released. The result is a view only: every write verb re-takes both, re-checks DJI Assistant 2, repeats
   step 5, runs `status`, passes `--expect-*`; a mismatch: "The goggles changed since the check. Press Check my goggles
   again." A run holds the slot from start to its own exit. The report form touches no adb while a run lives (it attaches
   the run log). After a Try, the PC screen's Start first needs a package `status` with nothing running (A8 q7).
**Keep.** Install = `install`, then `usb-off` (the contract: PC screen and ANALOG on one pair of goggles). During:
"Installing, step `{n}` of `{m}`: `{step}`. Do not unplug or switch off the goggles."; closing the window: "Installing.
The window closes when the goggles are safe." and it waits. After: "Installed. Switch the goggles off and on: ANALOG is
in the goggles' menu." Update: "Step 1 of 2: removing `{old}`...", "Switch the goggles off and on and connect them again.
This window continues by itself.", "Step 2 of 2: installing `{new}`...". The way out (Remove, the power-on switch,
`usb-off`) runs from the cached installing package or `remove_with`, offline too. Cut mid-write: the next check shows
"unfinished" with Remove. Whether the goggles still start after a cut at the start-up file write is not known (A8 q5).

## A3. Status line (Python-side state machine, one lock: check and spawn atomic, a second click is a no-op)

| State | Status line | Buttons |
|---|---|---|
| checking | "Looking at your goggles: connecting, then reading the firmware..." | Check (disabled) |
| downloading / verifying | "Downloading `{version}`: `{done}` of `{total}` MB." / "Checking the download..." | Cancel |
| starting | "Starting on the goggles. Do not unplug them." | Stop analog (pending; sent once at running or exit) |
| running (Try / older fw) | "Running until you switch the goggles off." / "Picture on. Closing this window stops it and puts the goggles back." | Stop analog |
| write verb | "Installing (Removing...), step `{n}` of `{m}`: `{step}`. Do not unplug or switch off the goggles." | - |
| installed | "Installed. Switch the goggles off and on: ANALOG is in the goggles' menu. Before any DJI firmware update, press Remove here first." | switch, Remove |
| stopping | "Putting the goggles back as they were. Do not unplug them." | Stopping... (disabled) |
| restored | "Done: analog is off. Switch the goggles off and on before you fly with a DJI drone: a relaxed security setting stays until then. The screen can be black for up to 10 seconds." | Start analog |
| still working (10 min) | "Still working. Do not unplug. If nothing changes, send us what you see." | Send what I saw |
| not as declared | "The analog run changed something it did not announce. Send us what you saw." | Send what I saw |
| not restored | "The goggles were NOT fully put back. Do not unplug them. Press Try the restore again. After Try, switching them off and on also clears it. After Keep, the copy of the start-up files is on this PC (`{path}`)." | Try the restore again, Send what I saw |
| error | "Stopped: `{plain reason}`. Nothing was changed on the goggles." Only when the package says so before its first write; raw text under "Details" and in the report. | Try again |

Cancel only before the first goggles contact. Window close during a Try: one Stop, then it waits; during a write verb:
no Stop, it waits. One name per action: "Stop analog" (Try), "Remove" (Keep).

## A4. "Help make it better, no coding needed"

Lead: "You don't need to code. The most useful help is a test: try a version, then tell us what you saw with one click."
1. **Tell us what you saw.** Outcome buttons and "Send what I saw" open Report a problem filled with analog version,
   firmware, mode, last status lines, program version (no serials, no paths). "Describe what the goggles showed: colour or
   black and white, clear or with bars, for how long." (The form sends no pictures.) "Name for the thanks list (optional)".
2. **Answer an open question**: one to three from the channel (`questions`), each with an answer box, same form.
3. **Do a task with your own AI assistant.** "Press Copy the helper prompt. Paste it into your AI assistant (Claude,
   ChatGPT or any other); it lists open tasks marked 'no coding' and helps you pick one. When it asks, make a free account
   on github.com; it explains every step. It makes the change with you: ask it in plain words what it changed and why. It
   sends your change to the project with your name on it (on GitHub this is called a pull request). A maintainer answers
   there, and GitHub emails you." Prompt: fixed text (analog repo, CONTRIBUTING, DCO sign-off, the 'no coding' place
   from the channel, "no secrets, bench only, never fly with it"). Copied, not opened.

## A5. What leaves the panel

Doors `analog_repo`, `analog_contributing`, `analog_roadmap`, `analog_issues`, `analog_join` (`gui/community.py`),
"Project page", "Watch the video", #344's "Get v0.4 for this PC", every release-page fallback; stale texts ("Alpha
0.3.1", "black and white", "right eyepiece only", "no colour yet", Light/Medium/Heavy/Pro). i18n: 33 `shell.analog_*`
keys in 8 languages; removed keys go everywhere, new keys into `en.json`. Old-door tests: `test_gui_u166_analog.py`, `test_gui_168_building.py`.

## A6. For the goggles-safety adversary (required, no release before `REVIEW: PASS`)

1. **FLAG:** Keep writes outside `/vendor/natartos` and `/data/local/tmp`: `/vendor/tinkerglass`, `/data/tinkerglass`, a
   start line in two files in `/cache/upgrade_test`, SELinux permissive at every power-on; Try on 1600 leaves the two
   folders. The built-in allowlists (A0) bound every later entry.
2. Older firmware: v0.4.2 writes to `/vendor` (#301 consent text), not checked against `/vendor/natartos`; no Start until
   a `menu-cli/1` wrapper is run by its exact sha256 through the panel on 01.00.1400 (Start, Stop, restored, status stock).
3. Power cut at the start-up file write: temp, fsync, rename; backup + sha256 manifest fsynced first; Remove restores a
   file only if it matches the manifest, else removes only the start line (A8 q5). Bench run before Keep ships.
4. tinkerglass' USB mode: the guard path never calls `reach()` or DUML; Keep ends with `usb-off`; G8 checks REV_0504.
5. Identity: one transport id, `model_gate`, strict incremental, `--expect-*`, re-read at every write verb.
6. Channel: signature, strict JSON, serial rules, sticky withdrawn, 24 h for Install, built-in copy texts only, permanent
   needs the mainpc key; never a shell command in the channel, only the entry fields and a named verb.
7. Restored rule (A0) and "switch off and on before you fly". 8. One USB user: slot, analog lock, every 2CA3 node, no
   adb from the report during a run, journal, no kill-server during a run, never terminate/kill, no timeout kill, DJI
   Assistant 2 never closed, sleep and shutdown blocked on write verbs.
9. A DJI firmware update with the start line present: untested (A8 q9); texts say "Remove first".
10. Foreign tinkerglass untouched; "Tap BACK at power-on" not tried, texts say so. 11. The PC copy of the start-up files
    is in the data folder; the program is one exe with no uninstaller: the panel shows that path and says "Remove first".

## A7. Tests without real goggles (stubbed `urlopen`, test key, fake `winpnp`, fake adb recording calls)

- Channel: 38460 both cards, Try first; 32055 `oneclick/1` listed, no Start, zero Popen; 99999 "Tell us your firmware".
  Signature good / no prefix / unknown key; laptop-only + permanent -> no Keep; two `status` keys, BOM, NaN -> cache.
  Serial lower, equal with other bytes, 11 digits -> rejected; serial 99 on a contract-2 file -> stored serial unchanged.
  raw fails, jsDelivr works -> used. NEG against #301: its HTTP 404 path falls back to v0.3.1.
- Withdrawn X re-listed by a later serial -> refused; both hosts fail, built-in copy lists uncached Y -> no download;
  cache 3 days old -> Install off, Try on; installed withdrawn X with `remove_with` Y -> Remove runs Y; cleanup keeps installers.
- Startable: permanent on 32055, `writes` ['/system/bin/x'], `adb_version` 36.0.0, kind powershell -> no Start/Keep;
  run reporting `wrote` ['/vendor/other'] -> "not as declared".
- Package: wrong prefix, size, sha256 -> refused before unzip; stop at size + 1; each bad member name -> nothing written;
  raise at member 3 -> next run re-extracts; edited unpacked file or a stray `json.py` -> refused before start.
- Device: none, two (Goggles 3 + Integra: zero DUML), REV_0540 + adb online e3t_zv902 -> Remove and `usb-off`, zero
  `reach()`/DUML; Integra, Goggles 2, N3, unknown DJI -> no Start, report filled with the model.
- Read: e3t_zv901 -> zero package calls; getprop '', '38460\r\n', 'error: device offline', timeout -> only the second
  counts; 38460 at Check then 32055 at Install -> zero writes; DJI Assistant 2 after Check -> Install refused; PC screen
  session or a lock held by a live pid -> zero adb; every call has `--adb`, `--transport-id`, `--expect-*`; "Send what I
  saw" during a fake install -> zero adb shell; Try then USB replug -> PC screen Start refused.
- Runner: parent closes the log reader after step 2 -> the runner still writes its done marker; host exception during
  install -> no `kill-server`; write verb sets and resets ES_SYSTEM_REQUIRED; window close during boot-off -> no Stop;
  during Try -> one Stop. Restored rule: {verb remove, ok, state installed}, exit 0 without JSON, `status` answering
  `end`, "NOT FULLY RESTORED" -> not restored; en restored strings contain "off and on", installed ones "firmware update".
- Stop: terminate/kill/os.kill/`taskkill`/`-StopOnly` patched to raise; Stop 0.5 s into a 3 s try -> `stop.request`, `end`
  after `try` exits, one runner at a time. Two threads call install() -> one spawn. Fake clock 10 min -> "Still working".
- `status` {tinkerglass: foreign} -> no Clean up, no Start. `--accept-risk` only after consent. DOM: one primary button
  per state, one external link, no "release page", "unzip", "Git Bash", "01.00.", "SELinux" in built-in en strings;
  textContent only. i18n: new keys in `en.json`, removed keys gone in all 8 files.

## A8. Open questions for the analog lead (* = contract item)

1. * Publish `channel` and `docs/goggles-link-contract.md`; keys by device/incremental; `--transport-id`,
   `--expect-device`, `--expect-incremental` (refuse before the first write); fields `adb_version`, `remove_with`,
   `needs_channel`, `use`, `changes`, `fw_name`, `result.wrote`; a run marker (ours vs foreign leftovers); `ANALOG_LOCK`
   honoured; "NOT FULLY RESTORED: unknown" when a run's summary is missing.
2. * A `menu-cli/1` wrapper for the 01.00.1400 colour files: status/try/end, final JSON line, the given `--adb`, no
   window, no Goggles Link exe, stop by `stop.request`, optional `--channel`. Until then 1400 has no Start.
3. Can the current `status`/`remove` handle an install by any earlier version or by hand?
4. Withdrawn: `end`, `remove`, `boot-off` still run (from `remove_with` if given); try and install never.
5. * Start-up files: temp, fsync, rename; backup + manifest fsynced first. What do the goggles do if cut at that moment?
6. * A running try stops by `stop.request`, polled by the run, which exits by itself.
7. Does try refuse after `end` without a power-off? Can the PC screen run after a Try, after `end`, after `usb-off`?
8. * `analog_cli.py` imports only a pinned list of standard modules (our exe bundles them in `hiddenimports`).
9. What does a DJI firmware update do with the start line present? Bench answer before Keep ships.
10. May the cable come out after "Running" on 01.00.1600?
11. * Key custody written down (not the keys); permanent entries signed by mainpc only; how a leaked key is revoked.
12. Release notes open with "Using Shramko Goggles Link 1.7.1 or newer? Its Analog FPV panel does all of this for you.";
    `notes_url` may point to a user page; "colour" in the v0.5.x notes if confirmed.

## B. The first screen: "Goggles 3" where it means "your goggles" (own small lane, see `171-lane-analog.md`)

Wrong today (en; the 8 languages share the keys): `gui/home.py:27` NOGOGGLES_TEXT / `py.home.nogoggles` and
`gui/ui/screens/home.html:59` / `home.plug_the_dji_goggles_3_into` ("Connect/Plug the DJI Goggles 3..."), the line the
owner sees; `device_profiles.py:40` SUPPORTED_TEXT "works with DJI Goggles 3 (zv902) only" (console,
`shramko_goggles_link.py:1134,1164`) and zv901 Integra `supported=False`, older than the README ("Integra supported since
1.6.1"); `faq.dji_goggles_3_goggles_2_and` (stale Integra part). Right as they are: head tracking, `video360.*`,
`picture.*_g3`, the analog texts. Code (`PROFILES` -> `classify_usb` -> `dispatch`): zv902 receiver; zv901 Integra bridge
(DJI Virtual Flight); zv900 Goggles 2 bridge, experimental; zv300 N3 refused, nothing sent. Proposal: `support`
('supported' | 'experimental' | 'no') per Profile (Integra 'supported'); `device_profiles.supported_sentence()` from
PROFILES; locales get a template with `{supported}`, `{experimental}`; a test builds the sentence from PROFILES and
fails if a first-screen key says "Goggles 3". Lines: nothing on USB: "Connect your DJI goggles to this PC with a USB
cable and switch them on. Works with DJI Goggles 3 and DJI Goggles Integra; DJI Goggles 2 is experimental." Goggles 3,
Integra, two: as today. Goggles 2: "DJI Goggles 2 connected (experimental)." N3: "DJI Goggles N3 found. This program
cannot show a picture on the N3 yet. Nothing was sent to it." (no Start; today Home shows the Goggles 3 steps while
`dispatch` refuses, read only, not run). Unknown DJI: "A DJI device is connected, but its model is not known. Start
asks it which model it is and stops if it is not supported."

Not verified (no goggles, no adb, read only): every A2 row; the 1400 package's `/vendor` path; a power cut during Keep;
adb in tinkerglass' USB mode (the contract's word, run on 1600 by the analog lead); v0.5.1 and `analog_cli.py` (not
published); analog_cli under our bundled interpreter; whether the N3 reaches the USB list; the `ANALOG_LOCK` default.

## Review log (r2 -> r3; R1 = safety review, R2 = pilot review)

- R1.1 blocker oneclick/1: applied (only `menu-cli/1` startable; 1400 waits for a wrapper, A8 q2; stop by `stop.request`).
- R1.2 blocker guard refuses the way out: applied; route confirmed by the contract (~15:00: adb without DUML in that layout).
- R1.3 blocker identity and stale read: applied (transport id, `model_gate` is at deploy_goggles3.py:899, not :950).
- R1.4 blocker false "restored": applied (restored rule, "off and on" text, NOT FULLY wins, contract item).
- R1.5 write cut partway: applied (run.log not a pipe, adb copy, journal, kill-server skip, sleep block, write verbs).
- R1.6 one USB user gaps: applied (2CA3 count, `ANALOG_LOCK`, report no adb, slot to exit, `adb_version`, after-Try gate).
- R1.7 channel widens writes: applied (built-in permanent, path and deny lists; `result.wrote`).
- R1.8 replay and stale copies: applied (equal serial byte-identical, sticky withdrawn, 24 h, built-in copy texts only).
- R1.9 withdrawn remover: applied (`remove_with`, never delete an installing package).
- R1.10 foreign tinkerglass: applied (run marker, no Clean up for foreign).
- R1.11 DJI firmware update: applied (texts, A8 q9).
- R1.12 Stop races start, double click: applied (state machine, pending stop).
- R1.13 zip path tricks: applied.
- R1.14 lenient JSON: applied.
- R1.15 key custody: applied (permanent needs mainpc; custody and revocation as A8 q11).
- R1.16 sys.path planting: applied (isolated runner in our exe, per-file hash list).
- R1.17 uninstaller deletes backups: refuted in part: no installer or .iss exists (one exe, `packaging/*.spec` only); applied as A6.11 text.
- R1.18 no timeout rule: applied.
- R2.1 blocker no frequency on 1400: refuted in part: the contract's 1400 entry is v0.4.2 (channel search, `-Channel`), not v0.4.0; 1400 Start withheld by R1.1; `needs_channel` picker added.
- R2.2 texts after Remove and End: applied (removed row, A8 q7).
- R2.3 Keep users never updated: applied (Update row and steps, "New" badge).
- R2.4 Try card "Changes" false for 1400: applied (per-entry `changes` from the channel).
- R2.5 no "Using it": applied (A1.8, `use` from the channel).
- R2.6 jargon: applied (plain texts, fold for paths and SELinux).
- R2.7 hard-coded firmware: applied (device/incremental keys, `fw_name`, "01.00." test).
- R2.8 report and update destinations: refuted for the form (`feedback.ENDPOINT` on our site, no account, a contact box exists); applied for update (`gui/update.py` opens the download page, said so).
- R2.9 python entry without Python: applied (our exe runs it; no PowerShell fallback).
- R2.10 "If something goes wrong": applied.
- R2.11 one-click outcome report: applied (A1.10, A4 lead).
- R2.12 pull request jargon, stale #28, thanks list: applied; the photo line replaced: the form sends no pictures (report.html:67).
- R2.13 non-Goggles 3 order: applied.
- R2.14 Check below warnings, no PC screen button: applied.
- R2.15 Keep vs PC screen, one switch: applied; the trade-off itself goes by the contract (`usb-off` after install).
- R2.16 End/Stop names: applied.
- R2.17 "do not update or downgrade": applied.
- R2.18 when to unplug: applied (A8 q10).
- R2.19 notes_url lands on Git Bash notes: applied (A8 q12).
- R2.20 Other versions before check, raw reasons: applied.
- R2.21 built-in "in colour": applied (from the headline).
