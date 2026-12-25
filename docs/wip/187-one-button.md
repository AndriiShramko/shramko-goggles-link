# Lane 187-one-button

The one-button law (U:/.../.claude/skills/goggles/references/one-button.md, owner 23.12.2026):
the program never asks anyone to install anything or to do a manual step Windows/macOS
can do for them. This lane fixes the Windows part for Integra, Goggles 2 and N3, and builds
the guard that stops new violations.

Branch `lane/187-one-button` off `origin/train-187`. Keep out of lane/187-capture-rate
(eyepiece_pc.py / bridge pacing), lane/190-foreign-mods (deploy_goggles3.py,
tinkerglass_guard.py), lane/187-small (encoders, keyframes, n3_video0.py).

## Design (settled)

- Goggles 3 already binds Microsoft WinUSB itself when MI_04 has no driver
  (winpnp.bind_winusb, setup_winusb, reach_service_mode's NoDriver loop). Integra/Goggles 2
  and N3 must do the same on MI_04.
- goggles-bridge's own `ControlUsb` (upstream usb_transport.py) is libusb0-only on Windows:
  `_windows_backend` hash-checks DJI's libusb0_device.dll (5.0.0.7). So WinUSB cannot go
  through upstream; it goes through OUR goggles_usb.WinUsbLink, which already speaks bulk
  0x04/0x85 and is what the Goggles 3 path uses.
- Driver routing for the bridge inner transport (new `BridgeOpener` in bridge_goggles2.py):
  - MI_04 service `libusb0*` (DJI's driver, person installed it) -> upstream ControlUsb,
    byte for byte as today (control_opener). Never replaced.
  - MI_04 service `winusb` -> our WinUsbLink behind a thin adapter (WinUsbBridgeInner).
  - no driver -> the launcher binds WinUSB first (bridge_path, mirror of Goggles 3), then
    the open sees `winusb`.
  - any other driver the person installed -> never replaced; used if usable, else a
    bridge-specific message (no install request).
- The device-selection safety (one-device rule, --goggles choice, bus_name match) stays in
  check_pick/device_selector; BridgeOpener carries `.by_name` like ControlOpener and forwards
  it (DJI path) / passes it as `strict` (WinUSB path).
- GuardedTransport, TEMPLATES, 56,000-byte limit, the two identity stages: untouched.
- Screen safety: WinUsbLink.write now verifies the full byte count went out (short write =
  UsbGone), parity with upstream ControlUsb's short-write guard.
- Give-back: --restore-usb already removes WinUSB from MI_03..07; it must also be offered when
  DJI Assistant 2 cannot see the goggles. Not given back at every Stop (that would be a
  permission prompt each run).

## Status

- [x] S0 status file + plan (this commit)
- [x] S1 goggles_usb.WinUsbLink short-write guard (+ unit test, neg control)
- [x] S2 bridge_goggles2: BridgeOpener (DJI->upstream unchanged, WinUSB->WinUsbLink),
      driver_problem accepts WinUSB, wiring in run_bridge/ask_model_first (+ tests, neg control)
- [x] S3 launcher bridge_path: bind WinUSB on MI_04 when no driver (mirror Goggles 3), never
      replace a person's driver, never the ambiguous e3t device; refuse a non-bridge model as before (+ test)

S3 pushed 576cecec

- [~] S4 N3: CANCELLED for this lane (lead 23.12). The whole N3 chain incl. its driver is lane
      187-n3-whole. This lane must NOT touch orchestrator/n3_*.py, n3_check.py, docs/n3-*.md or N3
      texts. N3 files go on the S7 guard allowlist with reason "lane 187-n3-whole".
- [ ] S5 give-back: offer restore in the window when Assistant 2 cannot see the goggles; doc why not every Stop
- [x] S6 texts (Integra / Goggles 2 only): BEFORE_START_BRIDGE (gui/texts.py + all 14 i18n locales,
      install clause stripped - machine locales NEED A NATIVE CHECK), the reach_service_mode Fatal
      (dropped "install DJI Assistant 2"), NO_CAPTURE_TEXT / NO_ENCODER_TEXT / "FFmpeg not found"
      (dropped `winget install`), docs/FAQ.md. AMD_DRIVER_TEXT left as a hint (x264 fallback runs the
      picture; not flagged). docs/warnings.md and README "winget"/"by hand" are descriptive - on the
      guard allowlist with reasons. Did NOT edit docs/n3-*.md or N3 strings.
- [x] S7 GUARD: scripts/one_button_guard.py scans i18n, gui/texts.py (all literals), console
      say/print and *_TEXT-style constants + raised Error/Fatal, README, FAQ, warnings; test
      tests/test_one_button_guard.py. ALLOW carries reason+owner per entry; N3 files = "lane
      187-n3-whole", mac/Linux = "1.9.0". Neg control on origin/main = NEG OK (7+ violations there).
      NOTE: the guard sees only English leaks; translated locales need a native check (recorded below).
- [~] S5 give-back: --restore-usb already removes WinUSB from MI_03..07 (so the bridge WinUSB on
      MI_04 is undone) and runs at --restore-usb and (via the launcher) is reachable from the window
      and uninstall. WHY NOT at every Stop: binding/unbinding WinUSB needs an elevated step (a Windows
      permission prompt) and restarts the interface; doing it each Stop would ask for a prompt every
      run and churn the driver, so the program keeps WinUSB bound and gives it back only on demand
      (--restore-usb / the window's "Restore USB" / uninstall). REMAINING (follow-up, GUI): a proactive
      offer in the window when DJI Assistant 2 is detected but cannot see the goggles - not done here
      (GUI lane work); the restore itself already works.
- [~] S8 driver-state tests with fakes: DONE via tests/test_bridge_winusb.py (WinUSB, DJI 4.x
      libusb0_dji, stock libusb0 -> our link; none + foreign -> refused without install words; lost
      link -> engine retry error; busy claim), tests/test_bridge_goggles2.py::test_driver_state_*
      (dji5/libusb/winusb/none/other) and ::test_driver_problem_* (no install words), DJI 5.x start
      unchanged via tests/test_181_g2_bridge.py + test_bridge_identity_first.py (all still green), two
      DJI via test_bridge_chosen_device.py, Goggles 3 named e3t via test_goggles3_hand_over.py.
      NOT yet as fakes: prompt declined / prompt timed out through bridge_setup_driver, and a re-plug
      mid-stream through the live engine - these are driven by setup_winusb's elevation result and the
      engine's reconnect; only the live run exercises the elevation prompt. Left for S8-extra / live.
- [x] S9 live scenario (below)

## Live scenario (S9) - for the live-run agent

This PC has DJI's driver 5.0.0.7 (libusb0_device) on the Integra's MI_04. Do NOT uninstall DJI
Assistant 2 or delete its driver package: that package is what Windows reinstalls to get back.

A. Baseline (the DJI-driver start must be unchanged, byte for byte):
   1. Integra on, cable in, More > DJI Virtual Flight on the goggles.
   2. Run the program on the Integra (window Home, or console `--experimental-bridge`).
   3. PASS: the PC picture shows in the goggles; the run log line says the device opened on
      `libusb0_device` / goggles-bridge ControlUsb (NOT WinUSB). FILM: the goggles screen, and the
      run log line naming the driver.

B. The no-driver / WinUSB path, without losing DJI's driver:
   1. Device Manager -> the goggles' "...MI_04" interface -> Uninstall device. Do NOT tick "Delete
      the driver software for this device": that keeps DJI's driver package on the PC so step D can
      bring it back. After uninstall, MI_04 shows no driver (yellow mark).
   2. Run the program on the Integra again. It finds no driver on MI_04 and asks Windows once for
      permission ("Do you want to allow this app to make changes?" -> Yes) to set up WinUSB, then
      streams. PASS: exactly one Windows permission prompt; the picture shows; the run log says the
      device opened on WinUSB (LinkTransport / "WinUSB iface 4"); NOTHING on screen or in the window
      asked to install DJI Assistant 2, Zadig, FFmpeg or to run as administrator. FILM: the one
      permission prompt, the goggles screen, the window/console text, and Device Manager MI_04 = WinUSB.

C. A re-plug mid-stream: with the picture up (WinUSB), pull the cable and plug it back in. PASS: the
   picture comes back by itself (the window says the goggles left and came back); no new prompt.

D. Give the driver back:
   1. Run `--restore-usb` (console) or the window's Restore USB. Answer Yes to the one prompt.
   2. PASS: the output says MI_04 is no longer on WinUSB; after the rescan DJI's own driver is back on
      MI_04 (DJI Assistant 2 can see the goggles again), and step A streams again on libusb0_device.
      FILM: Device Manager MI_04 = libusb0_device after restore, and a baseline stream (A) again.

What only the live run can show: the real Windows permission prompt and its timing; that WinUSB
streams a real picture at the bitrate without the screen going black (the 56,000-byte frame guard is
unit-tested but the panel is not); that --restore-usb truly returns MI_04 to DJI's driver on this
hardware; the re-plug reconnect on WinUSB.

## Locales needing a native check (S6)

The DJI-Assistant install clause was stripped mechanically from `py.texts.before_bridge` in all 14
i18n files. English (en.json + gui/texts.py) is final. The 13 machine/translated locales (cs, de,
fr, hu, id, it, nl, pl, pt-BR, ru, tr, uk, zh-Hans) now read grammatically but a native speaker
should confirm the shortened sentence: NEEDS NATIVE CHECK.

## Cost notes

- Most turns went to making BridgeOpener route by the faked `pnp` (not real winpnp) so the existing
  simulated bridge tests kept passing, and to the i18n edits (a json.dump reformatted all 14 files;
  had to revert and do a formatting-preserving per-line regex). Cheaper next time: read one existing
  simulated bridge test first to learn the `pnp`/`control_opener` seams before writing the opener, and
  never round-trip locale JSON through json.dump - edit the one value in place from the start.
