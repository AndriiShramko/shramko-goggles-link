# Lane 181-n3 / bug B-063: the N3 firmware gate and the end of the USB-composition switch

Worktree: `C:/dev/ggl-wt/181-n3`, branch `wip/181-n3-gate`, based on `origin/train-181`.
Code + unit tests + docs. No goggles on this PC: every goggles-path change is **not live-verified
(needs an N3 tester)**. All N3 behaviour stays behind `--experimental-n3-*`.

Bug: N3 firmware `01.00.1100`, Windows 10, Goggles Link 1.8.0, experimental N3 connection ->
Device Manager Code 28 on the RNDIS adapter and two blue screens in `usb80236.sys` / `RNDISMP6.sys`.
Research read first: `lead-reports/review-39/n3-g2-working-code.md` (in the Obsidian vault).

## Status

- [x] **Decision 1 - firmware gate before ANY USB activity.** `orchestrator/n3_firmware.py`:
      `allowed_firmwares()` / `is_allowed()` / `gate_refusal(fw)` allow only `01.00.0900` and
      `01.00.0400` (the two `picture` verdicts, so gate and evidence table never drift). Every other
      firmware, unknown and empty included, is refused with a plain ASCII text that says it crashed
      Windows on 1100 (B-063) and links `docs/n3-firmware.md`. Wired into `n3_adb.run` / `run_sweep`
      before `refuse_usb` / `open_link`, into `n3_stream_mode` before `in_adb_composition`'s libusb
      open. The number comes from the user: console `--n3-firmware=NUMBER` (launcher
      `n3_firmware_arg`, `check_argv` accepts it), window firmware pick (see "what is left").
      Passive read from USB descriptors is not reliable for the N3 firmware, so the user tells us.
      Tests: `tests/test_n3_firmware.py::test_gate_*`, `tests/test_n3_adb.py::test_blocked_firmware_refused_before_any_usb`,
      `::test_no_firmware_number_is_refused_before_any_usb`, `::test_allowed_firmware_reaches_the_port`,
      `::test_sweep_is_gated_too`.
- [x] **Decision 2 - stop on an absent / disabled / Code-28 (INACTIVE) RNDIS adapter.**
      `n3_adb.activate` now stops on `INACTIVE` as well as `NOTFOUND` / `ERROR` (was NOTFOUND/ERROR
      only); `ensure_host_ip` logs a Code-28-specific hint. One libusb open per attempt (unchanged:
      `open_link` opens once, `spawn_shell` reuses that link); no repeated probing (the adb-poll
      loop went away with the composition switch). Test:
      `tests/test_n3_adb.py::test_activate_stops_on_an_inactive_code28_adapter`.
- [x] **Decision 3 (scoped per the fallback clause) - the USB-composition teardown/rebuild is gone.**
      Removed `USB_ADB_SH`, `STOCK_USB_SH`, `USB_ADB`, `verify_adb`, `revert`, the `SCRIPTS` loop and
      the `setprop sys.usb.config none` -> rebuild from `STOP_REVERT_SH`. `activate` now opens a root
      command channel on `192.168.60.2:4444` over the **stock RNDIS** composition and changes nothing
      about the USB composition (the E420Z-main / plisek98 "never touch `sys.usb.config`" model). No
      new third-party code was copied in (the fix is removal + gate), so no `CREDITS.md` / header /
      `Co-authored-by` is owed; E420Z stays credited where it already is (the sweep probe, NOTICE,
      THIRD_PARTY). Tests: `tests/test_n3_adb.py::test_the_module_never_changes_the_usb_composition`,
      `::test_scripts_are_plain_readable_shell`.
- [x] **Decision 4 - texts + firmware page.** Eight texts in **all 14** window languages
      (`goggles.n3_which_firmware`, `goggles.n3_firmware`, `goggles.n3_choose_firmware`,
      `goggles.n3_another_firmware`, `goggles.n3_firmware_help_page`, `py.goggles.n3_firmware_ask`,
      `py.goggles.n3_firmware_blocked`, `py.goggles.n3_firmware_other`), synced into `shell.html` by
      `scripts/sync_shell_i18n.py`; its check `tests/test_gui_i18n.py` (headless Edge) 45 passed. The
      pl "crashed" wording was corrected ("Windows uległ awarii"). Test:
      `tests/test_gui_goggles.py::test_every_window_language_has_the_firmware_gate_texts`.
      `docs/n3-firmware.md`: "The firmware gate" section + the B-063 evidence in the table; worded to
      the page rules of `tests/test_gui_168_building.py` (no flags, no "ADB", no promises). That test
      already failed on train-181 (stale `0500` row); the row now says "`01.00.0500` and older | Does
      not start ... (`01.00.0400` above is the one exception)" and the test passes.
- [x] **The window's firmware picker** (coordinator, second round). `gui/ui/screens/goggles.html`, N3
      picture card: a label saying where to see the number (goggles Settings > About, or DJI Assistant
      2), a `<select id="gg-n3fw">` (empty "Choose the number", the six known N3 numbers, "Another
      number"); the start button stays disabled until the box is ticked AND a number is picked; only
      then `api.goggles.n3_stream(risk_ack, fw)`. A refused pick returns `help: true`: the gate text
      shows and a "How to check or roll back the firmware" button calls the new contract method
      `GogglesApi.n3_firmware_help()` (opens `docs/n3-firmware.md` on GitHub). The button sits in the
      lockable fieldset, so it is never offered during a session (`test_gui_ui_rules_b`). Backend
      `gui/goggles.py` `n3_stream(risk_ack, firmware=None)`: no pick -> `n3_firmware_missing`; unknown /
      "other" -> `n3_firmware_blocked` (other text); known blocked -> `n3_firmware_blocked` (names the
      number); allowed -> `run_session(['--experimental-n3-stream', '--n3-firmware=<canonical>'])`. No
      refusal starts a session. Contract pinned in `tests/test_gui_contract.py`. Tests
      `tests/test_gui_goggles.py::test_n3_stream_without_a_firmware_pick_starts_nothing`,
      `::test_n3_stream_refuses_a_blocked_pick_and_offers_the_help_page`,
      `::test_n3_stream_passes_an_allowed_pick_on_as_the_canonical_number`,
      `::test_n3_firmware_help_opens_the_firmware_page`, `::test_the_screen_asks_the_firmware_before_the_n3_start`.

## Negative controls

Each new behaviour was proven to fail on `origin/train-181` with
`.claude/skills/limit-safe-work/scripts/neg_control.py` (results in the lane commit message / the
worker reply). The firmware-gate tests import `n3_firmware.gate_refusal`, which does not exist on
train-181; the INACTIVE and no-composition tests fail on train-181's `activate` / module source.

- [x] **Decision 5 - the PC picture over the stock RNDIS link follows OpenN3Display (user-confirmed).**
      `orchestrator/n3_video0.py` replaces the old `n3_video` (adb reverse + eyepiece_bridge). It does
      exactly what `nitinbngowda/OpenN3Display` (GPL-3.0-or-later, commit `38f6c0d` / v0.4.2) does on a
      user's N3 on fw `01.00.0900`: push a small standalone receiver `n3_video0_rx` to OUR OWN folder
      `/data/local/tmp/shramko-n3/` (review 39 decision 4; chmod 755, SHA-256 verified; zero `/vendor` / `/system` writes, nothing
      at boot), stop the DJI screen (`setprop dji.glasses_service 0`), launch
      `n3_video0_rx --port 5572 --width W --height H --nframes 8 --max-queued 3`, and stream the desktop
      as `[u32 LE len][Annex-B AU]` over **TCP 5572** on the stock RNDIS link (`192.168.60.2`), with
      OpenN3Display's exact low-latency FFmpeg settings (h264_nvenc p1/ull/zerolatency, cbr 12M, g 120,
      aud 1; 1080p60 default). On stop: SIGKILL the receiver, `setprop dji.glasses_service 1`, remove the
      receiver + log (the receiver also self-restores the DJI screen if the PC link drops). The only
      change from OpenN3Display is HOW the root commands are issued: over this branch's stock-RNDIS `nc`
      command channel (`n3_adb.one_shot`, 192.168.60.2:4444), never `adb shell`, so the USB composition
      is never changed (bug B-063). Ported code (AU framing, FFmpeg settings) credited in the file header,
      `CREDITS.md`, `THIRD_PARTY.md`, `NOTICE`; receiver binary bundled in `goggles-mods/dist-n3-video0/`
      (SHA-256 `ae4ce595…49eb`, matches upstream manifest). `n3_stream_mode` now: gate -> `n3_adb.run`
      (channel up) -> `n3_video0.run`; `--stop` via `n3_adb.STOP_REVERT_SH` (stops `n3_video0_rx`,
      restores the screen). Tests `tests/test_n3_video0.py` (framing, FFmpeg settings, the full push ->
      stop-UI -> launch-5572 -> stream -> restore order and the no-LISTEN restore path),
      `tests/test_n3_screen_restore.py`, `tests/test_n3_receiver_separation.py`,
      `tests/test_n3_adb.py::test_stop_device_script_stops_the_openn3display_receiver`,
      `::test_n3_stream_mode_follows_the_openn3display_path`. Not live-verified (no N3 on this PC).

- [x] **Reproducible-build proof for the bundled receiver (gate G6), on the lead's order.** Fresh clone of
      OpenN3Display at `38f6c0dcd09d975707f760bfec55e35827adbafa` (v0.4.2) in
      `U:/Temp/quarantine/n3-src/OpenN3Display-build`; the shipped receiver's `.comment` / NDK note say
      NDK r26b (clang 10552028, `r26b 10909125`), so the official `android-ndk-r26b-windows.zip` was
      fetched from Google (661624075 B, SHA-1 `17453c61…732e` = Google's `repository2-3.xml`, SHA-256
      `a478d43d…691e`). Upstream's compiler line only (no upstream script run):
      `aarch64-linux-android28-clang -O2 -Wall -Wextra -fPIE -pie -Wl,--export-dynamic n3_video0_rx.c -o n3_video0_rx -ldl`
      -> `ae4ce595…49eb`, **identical** byte for byte to the shipped file (NDK r26d builds other bytes,
      same size 36800). Kept the binary; the exact sources (`src/n3_video0_rx.c`, `src/v0_link.h`), a
      `build.sh` (checks source SHA-256, optional `UPSTREAM` compare, builds, fails unless identical) and a
      `README.md` now sit in `goggles-mods/dist-n3-video0/`; entry with the proof in
      `scripts/reviewed-binaries.txt`; OpenN3Display added to `scripts/fetch_upstreams.ps1`; CREDITS /
      THIRD_PARTY / NOTICE say "rebuilt by us". Found on the way and fixed: neither packaging spec bundled
      `goggles-mods/dist-n3-video0/` (the frozen app had no receiver), and `n3_firmware` / `n3_video0`
      were missing from the Windows spec's hiddenimports (`tests/test_spec_hiddenimports.py` and
      `tests/test_gui_spec_lane_modules.py` failed on 0750607f). Tests
      `tests/test_n3_receiver_separation.py::test_n3_video0_receiver_has_its_source_and_build_script_next_to_it`,
      `::test_packaged_apps_carry_the_n3_video0_receiver_folder` (NEG OK on 0750607f, with the hiddenimports test).

## Review 39 adversary fixes (round 2, 18.12.2026)

Adversary report `lead-reports/review-39/adversary-181-n3-g2.md` (N3 part). All seven lead decisions:

- [x] **1 (High) - the risk note and the open channel.** The risk note in all 14 languages
      (`gui/ui/i18n/*.json`, synced into `shell.html`, English in `goggles.html`) now says plainly: a
      ROOT command channel is opened on the goggles for the session, a small receiver is copied over, the
      DJI screen is paused; Stop or power-off returns everything; nothing starts at boot. And Stop, a
      dropped PC link and a window close now CLOSE that channel: `n3_stream_mode`'s `finally` runs
      `n3_adb.stop_and_revert` (kills the `nc -l` listener, as `--stop` does) on every exit. Tests
      `test_gui_goggles.py::test_the_n3_risk_note_tells_the_truth_in_every_language`,
      `test_n3_adb.py::test_n3_stream_mode_closes_the_command_channel_on_every_stop`.
- [x] **2 (Medium) - the receiver SHA is pinned in the program.** `n3_video0.RECEIVER_SHA256` (= the value
      in `goggles-mods/dist-n3-video0/SHA256SUMS.txt`). `push_receiver` checks the bundled file against it
      before any push (refuse + nothing pushed on mismatch) and checks the pushed file again;
      `verify_device_receiver` checks the file on the goggles against it right before launch (mismatch =
      delete + launch nothing). Tests `test_n3_video0.py::test_the_pinned_receiver_sha_agrees_with_the_manifest`,
      `::test_a_damaged_bundled_receiver_is_refused_before_any_push`, `::test_a_damaged_device_receiver_is_not_launched`
      (real binary, the check not mocked away, as `deploy_goggles3.py:1095-1113`).
- [x] **3 (Medium) - the restore guard and the console dead man.** `n3_video0.run`'s `try/finally` now starts
      BEFORE `stop_stock_ui` (the first display change), so Stop/close at any moment restores the screen; a
      restore error is one plain line, no traceback (`except OSError` in the finally). The console-close
      safety net from train-181 is back: `n3_stream_mode` installs `deadman` with `n3_video0.emergency_stop`.
      Tests `test_n3_video0.py::test_a_stop_while_stopping_the_dji_screen_still_restores_it`,
      `::test_a_restore_failure_is_a_plain_line_not_a_traceback`.
- [x] **4 (Low) - our own folder, full-path kill.** `DEVICE_SCRATCH = /data/local/tmp/shramko-n3` (not
      OpenN3Display's `odji`). Stop/restore kill the receiver by its FULL PATH (`pkill -9 -f <path>`, never
      `-x`/a bare name, never a PID) and remove only our own folder (`rm -rf`), so a separately installed
      OpenN3Display is never touched. `n3_adb.STOP_REVERT_SH` updated to match. Tests in
      `test_n3_adb.py`, `test_n3_screen_restore.py`, `test_n3_video0.py`.
- [x] **5 (Medium) - analog guard covers the receiver dir.** `analog_channel.WRITES_DENIED_DIRS` gains
      `/data/local/tmp/shramko-n3`, and `GGL_TMP_MORE` gains `shramko-n3`, so `write_allowed` refuses the
      folder and everything in it. Test `test_analog_package.py::test_write_allowed_refuses_the_n3_receiver_folder_and_everything_in_it`.
- [x] **6 (Medium) - the touched test and the stale log line.** `test_analog_package.py` fixed to the current
      truth (eyepiece_bridge push removed, shramko-n3 pinned as ours). The `n3_adb.activate` "not built in
      this branch yet" log line and the stale usage / dispatch comments are corrected.
- [x] **7 (Low) - 0.0.0.0:5572.** The receiver binary stays upstream's (rebuilt byte for byte); the bind to
      every interface and that the N3 has only the USB RNDIS link in use is documented in `docs/n3-firmware.md`.
      No read-only pre-launch interface check is added on the PC side (no goggles to verify it): documented only.

Seen in round 5, not caused by it: `tests/test_deploy_guard.py` + `tests/test_linux_adb_pin.py` give 12 failed /
72 passed on this PC both on `0f668e2d` and on the fixed branch (launcher exits with `SystemExit: 3`); cause not
investigated (environment on this PC is likely). Left to the lead's full-suite run.

## Merge of origin/train-181 (with wip/181-models), 18.12.2026

- [x] **Merged `origin/train-181` (aafb2bcb) into this branch** (merge 45bc5696). Conflicts: `shramko_goggles_link.py`
      `n3_stream_mode` and `gui/ui/shell.html` (generated; rebuilt with `scripts/sync_shell_i18n.py`).
- [x] **The models lane's N3 Keep check is back, on the receiver path.** `shramko_goggles_link.py` `n3_stream_mode`
      (`kept = n3_analog_kept(...)`, line 3692): after the firmware gate and `n3_adb.run` (the channel is needed to
      ask), before the dead man, `n3_video0.run`, the receiver push and the DJI-screen stop. Same read-only query as
      the models lane (`gui/analog.py model_kept_on`: `getprop ro.build.product` + one `ls -d`), sent over
      `n3_adb.one_shot` instead of adb; `n3_analog_kept(shell)` now takes a command callable. Refusal: the models
      lane's `N3_ANALOG_KEPT_TEXT` + `(found: ...)`, return 1, then `n3_adb.stop_and_revert` closes the channel this
      start opened (as every other end of the path). That text has no i18n key on train-181 (the window's
      `py.stream.analog_keep_model` belongs to `ANALOG_KEEP_MODEL_TEXT`, untouched). The old adb-bridge
      `n3_video` / `n3_restore_stock` stay removed. Not live-verified (needs an N3 tester with Keep installed).
      Tests `tests/test_gui_181_models.py::test_the_n3_pc_screen_stops_before_its_receiver_when_analog_is_kept_there`,
      `::test_a_keep_on_the_n3_pushes_nothing_and_leaves_the_dji_screen_alone` (NEG OK on 5930b477: rc 0, receiver
      ran), `::test_with_no_keep_on_the_n3_the_receiver_path_goes_on_after_the_check`. Fake channel only; the gate
      and the check run for real.
- Checks: N3 + analog + GUI + i18n test files (112 files) 2028 passed, 7 skipped; `scripts/gates.py --only
  G1,G2,G5,G6,LINKS --base origin/train-181` 5 run, 0 failed. No one-copy-lock failures on this run; train-181's
  `tests/conftest.py` fix 23c8d709 was not on origin at merge time.

## What is left (not done in this branch)

1. **The `--experimental-n3-sweep` d6-wall probe** is behind the firmware gate (it opens libusb on the
   N3), so the 11/13 wall can no longer be probed on hardware from this tool. Correct trade per decision 1.

## Cost notes

Most turns went to tracing every test that referenced the removed symbols (`USB_ADB`, `SCRIPTS`,
`verify_adb`) across `test_n3_adb.py` and `test_analog_package.py`'s source-sweep lists. A single
grep for the symbols across `tests/` up front (done late) would have saved two edit-run cycles.
Round 2 (picker + 14 languages): the most turns went to tests outside the obvious ones that pin the
goggles screen and the firmware page (`test_gui_contract`, `test_gui_ui_rules_b`, `test_gui_168_building`).
Grepping `tests/` up front for the screen's file name and the page path would have caught them at once.
Round 3 (OpenN3Display transport): the most turns went to reading OpenN3Display's device/streamer code
to separate its RNDIS-TCP video path from its session-ADB bring-up, then reconciling its `adb shell`
steps with this branch's no-composition `nc` command channel. Reading `docs/SAFETY.md` + `device.py`
`start_receiver`/`restore_stock_ui` and the `README` "how it works" diagram first (as done) was the
cheap route; the few retried turns were the injected-`one_shot` test recorder needing phase-aware
`getprop` (stopped before launch, running after) -- pinning that in the recorder up front would have
saved two run cycles.
Round 4 (G6 build proof): the most turns went to the toolchain: reading the shipped binary's `.comment`
/ `.note.android.ident` first showed r26b, not the local r26d; Git Bash `unzip` with a member pattern
silently extracted nothing, Python `zipfile` did it. Checking the binary's NDK note before any trial
build, and extracting with Python at once, would have saved three turns.
Round 5 (review 39 fixes): the most turns went to the analog sweep test's interaction with the new
folder name -- the test scans orchestrator sources for every `/data/local/tmp/<name>` literal, so my
docstrings mentioning `/data/local/tmp/odji` briefly pulled `odji` into the swept set and failed the
write_allowed loop, and the doc page's banned-word test (`test_gui_168_building.py`) rejects the word
"root". Reading both of those test contracts before editing the prose would have saved two run cycles.
Merge with train-181: the most turns went to the 6-minute N3/analog/GUI/i18n run (backgrounded by the harness, then
a wait loop). Resolving by line-range deletion of the old side plus two Edits was cheap; a `-k` list of the
touched test files instead of all 112 would have cut the run, but the task asked for the full set.
