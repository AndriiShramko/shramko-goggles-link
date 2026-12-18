# Lane 181-n3-onebutton: N3 analog Try behind one start, as on a Goggles 3

Worktree `C:/dev/ggl-wt/181-n3-onebutton`, branch `wip/181-n3-onebutton`, base `origin/wip/181-n3-gate` (`aa84d311`).
Source: the analog lead's checklist in the GL dev-lead inbox (18.12, analog PR #219,
`docs/research/n3/N3-one-button-evidence-2026-12-18.md`). No goggles and no N3 on this PC: every goggles-side
step below is **not live-verified (needs an N3 owner on 01.00.0900, analog issue #73)**.

Safety order kept: firmware gate before any USB activity (B-063); no USB composition change; stop on INACTIVE /
Code 28 (unchanged `n3_adb.activate`); the old values kept on the PC + rollback + power-cycle recovery; never
firmware, bootloader, `/system`, `/vendor`.

## Status

- [x] **Item 1 - DJI Assistant 2 before the N3 activation.** Finding: `main()` already ran `assistant_gate`
      (asks the person, `winpnp.close_dji_assistant`) for the N3 flags, and the window checks before every
      session. What was missing is the Goggles 3 path's re-check right before the goggles are touched: now
      `n3_adb.run` / `run_sweep` call `assistant` (default `n3_adb.assistant_refusal`, the process list only) after
      the firmware gate and before `refuse_usb` / `open_link`; the launcher passes its own `assistant_gate`
      (`n3_adb_mode`, `n3_sweep_mode`, `n3_stream_mode`, `n3_analog_mode`). Tests
      `tests/test_n3_onebutton.py::test_the_n3_activation_opens_no_usb_while_dji_assistant_runs[run|run_sweep]`,
      `::test_the_console_n3_modes_recheck_assistant_with_the_goggles3_gate`. NEG OK on aa84d311 (4 failed:
      the port was opened with Assistant running).
- [x] **Item 2 - one start: temp-root -> the analog package's Try.** `orchestrator/n3_onebutton.py` `run()`:
      preflight -> `n3_adb.run` (root channel, stock RNDIS) -> identity over the channel (`ro.build.product`
      e3t_zv300, incremental 29024) -> Keep check (`n3_analog_kept`) -> old adb values read and logged ->
      `setprop service.adb.root 1; setprop service.adb.tcp.port 5555; stop/start adbd` (no `sys.usb.config`, no
      `persist.*`) -> `adb connect 192.168.60.2:5555` -> the analog package's `try` -> on every end (also error,
      Ctrl+C) `end`, `adb disconnect`, old values back (adbd started again only if it ran), channel closed
      (`n3_adb.stop_and_revert`). Launcher flag `--experimental-n3-analog --n3-firmware=01.00.0900
      --analog-package=FOLDER` (`n3_analog_mode`); the analog verbs go through the analog panel runner's own
      `Runner.params` / `cli_args` (`--no-service-mode --accept-risk`, model e3t_zv300) in the hidden mode, as on
      a Goggles 3. Windows spec hiddenimports gains `n3_onebutton`; `docs/warnings.md` says what it changes.
      Tests `test_n3_onebutton.py::test_one_start_*`, `::test_the_rollback_*`, `::test_a_stop_during_the_try_*`,
      `::test_a_refusal_after_the_preflight_*`, `::test_no_adb_answer_*`, `::test_the_console_one_button_wires_*`.
      NEG OK on aa84d311 (collection error: the module does not exist there).
- [x] **Item 3 - firmware preflight.** `n3_firmware.onebutton_refusal`: 01.00.0900 only; 01.00.1000+ get
      `DOWNGRADE_TEXT` (a one-time downgrade to 0900 in DJI Assistant 2 is the user's own step; this program never
      changes the firmware; nothing changed). `gate_refusal` appends the same sentence for 1000+. The preflight
      runs before adb lookup and USB in `n3_analog_mode`. Tests `::test_the_one_button_preflight_allows_0900_only`,
      `::test_1000_and_newer_are_told_*`, `::test_a_1300_one_button_start_touches_nothing`. NEG OK on aa84d311
      (collection error: `onebutton_refusal` does not exist there).
- [x] **Item 4 - `zv300` stays `refused`** in `device_profiles` until an owner on 0900 confirms the picture
      (analog #73). Pinned by `::test_the_n3_profile_stays_refused_until_hardware_confirms`.

## What is left

1. **The window button.** `gui/analog.py` reads models over USB adb (`usb_facts`, `one_adb` by transport id); the
   N3's adb is on TCP over RNDIS here, so the panel's N3 Try cannot call this chain yet. Needed: a panel path for
   a listed model with `needs: root-adb` that runs `n3_analog_mode` with the package the panel prepared
   (`PackageStore.prepare` of the `models` offer) instead of the USB-adb identity.
2. **Live check on an N3 on 01.00.0900** (owner, #73): that adbd listens on 192.168.60.2:5555 after the setprops
   without any USB composition change, that Windows keeps the RNDIS adapter up through the adbd restart (B-063
   class), and that the rollback leaves `service.adb.tcp.port` / adbd as before.
3. The fw 11/13 d6 sweeps (`--experimental-n3-sweep`) stay behind the firmware gate (lane 181-n3 decision 1).

## Cost notes

