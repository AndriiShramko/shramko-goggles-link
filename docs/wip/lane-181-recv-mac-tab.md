# lane/181-recv-mac — the Mac app's "Goggles -> Mac" tab

Worktree `C:/dev/ggl-wt/181-recv-mac`, branch `lane/181-recv-mac` from `lane/181-recv` 0337adda. Files owned:
`mac-app/**`, this file. No push, no goggles, no USB, no network.

## Status

- [x] 1. Python helper `mac-app/backend/gl_receive.py` + `mac-app/backend/tests/test_gl_receive.py` (8 tests, fake USB
      link with pretend goggles). Bundle: `scripts/build_app.sh` copies `gui/__init__.py` + `gui/recv/` into
      `Resources/upstream/gui/`; `scripts/check_core.py` asserts `gui.recv.usbnet` / `session` load from the app.
- [x] 2. Swift core (not compiled here: no Swift toolchain on Windows): `GogglesLinkCore/ReceiveStream.swift` (unit framing, status line parse, Annex-B -> NAL units),
      `Toolchain.receiveCommand`, tests `Tests/GogglesLinkCoreTests/ReceiveStreamTests.swift`.
- [x] 3. Swift app (not compiled here): `ReceiveProcess` (in `BackendProcess.swift`, see below), `LiveVideoView.swift`
      (AVSampleBufferDisplayLayer feeder), `ReceiveModel.swift`, `ReceiveTab.swift` rewritten (beta mark, picture,
      Start/Stop, Record/Stop recording, Show in Finder, measured size/fps/Mbit/s, steps, exclusion text),
      `AppModel` (`receiver`, `canStartReceiving`, `startReceiving`, `isSending`; send `canStart` and uninstall off
      while receiving), `MainView` (`ReceiveTab(model:)`), `DirectionTabs` badge "research" -> "beta",
      `de.lproj`: 7 obsolete keys out, 30 new keys in (checked by a script against the literals; the real check is
      `scripts/check_localization.sh` on a Mac).
- [ ] 4. Lead: macOS CI compile (`swift build` / `swift test` of mac-app/app, `check_localization.sh`, the app job
      with `check_core.py`); send compile errors back. Then a Mac with real goggles.

## Design (and why it differs from the brief)

- Helper = the core's `ReceiveSession` (phases, stall re-request, stats, recording by copy) over the core's
  `UdpLiveSource` (darwin: RNDIS over libusb). It is wrapped, not re-implemented: a tee source hands each unit to
  stdout, the session's preview slot gets a no-op (the app decodes itself), ffmpeg is only the remux by copy.
- stdout carries each goggles unit as 4-byte big-endian length + Annex-B bytes, not one raw Annex-B stream: the app
  then hands a unit to the decoder the moment it is whole (a raw stream needs the next start code first = one unit
  more delay) and needs no Annex-B access-unit detection. Bytes are unchanged.
- The pipe queue is 8 units and never blocks the receiving thread (acks must keep flowing); after a drop it waits
  for a unit with an SPS.
- Recording stays in Python (`gui/recv/record.py`: raw .h264 while it arrives, `ffmpeg -c copy` to .mp4 on stop;
  without ffmpeg the .h264 stays). Started/ended by SIGUSR1/SIGUSR2. Not GogglesLinkRecorder: see step 3 notes.
- Picture: the app's own `LiveVideoFeeder` (AVSampleBufferDisplayLayer, VideoToolbox decodes; each unit's NAL
  units re-wrapped start code -> length into one sample with DisplayImmediately; SPS/PPS -> format description),
  not `player-recorder`'s StreamPlayer: (1) it is a separate SwiftPM package (tools 5.10) whose every target uses
  `unsafeFlags`, which SwiftPM refuses in dependencies at least for remote packages (for a local path dependency
  not verified here), so linking it into the app is a build risk this lane cannot check; (2) its ReceiveSession is
  a strict gate (refuses B-frames, field pictures, parameter set changes, "uncertain" pictures, needs an explicit
  rational rate, fails a run when the sync window ends without a validated IDR). What DJI's live view carries is
  unknown until a Mac sees it; a live view should show whatever VideoToolbox decodes. Swapping in StreamPlayer
  later only touches `LiveVideoFeeder`.
- Recording not by GogglesLinkRecorder for the same package reason, and because the core's tested
  `record.py` already does copy-only recording with the measured rate.
- `ReceiveProcess` lives in `BackendProcess.swift`: `tests/test_mac_app_contract.py` pins the Swift files that
  start a program to `['BackendProcess.swift', 'SystemProbes.swift']` (a separate file failed that test).
- Record buttons are enabled only after the first status line: before that Python has not installed its
  SIGUSR1/SIGUSR2 handlers and the default action would end the helper.
- The helper takes the same one-copy guard (`orchestrator/instance_guard`) as the sending helper: sending and
  receiving can never run together, also from the command line (exit 3, message 'busy').

## Tests and negative controls

- `pytest -q mac-app/backend/tests/test_gl_receive.py` -> 8 passed; `python -m unittest -q` in
  `mac-app/backend/tests` -> 141 tests OK (6 skipped). `ruff check` on both files: All checks passed.
- NEG OK for each of the 8 tests (neg_control.py, ref lane/181-recv, gl_receive.py absent -> exit 2).

- Also run: `pytest -q tests/test_mac_app_contract.py tests/test_gui_181_recv_tab.py tests/test_gui_u167_recv_tab.py`
  -> 48 passed (after moving ReceiveProcess into BackendProcess.swift).
- Swift tests `Tests/GogglesLinkCoreTests/ReceiveStreamTests.swift` (framing at every cut, broken length, NAL split,
  length prefix, status parse, every phase, other lines, receive command): not run, no Swift here; no NEG for them.

## Texts fix 18.12

- [x] ReceiveTab steps follow the goggles' real names ("OTG Wired Connection to Computer", "Share Liveview to Mobile
      Device via Wi-Fi"), a no-picture line under the steps, two status lines; de.lproj in step (guard:
      tests/test_gui_181_recv_steps.py checks every English line is a de.lproj key). Not compiled (no Swift here).

## Service mode from Start, no hands in the goggles' menu (branch lane/181-recv, 18.12)

- [x] `gl_receive.py` `choose_source()`: relay file checked first (`relay_problem`, pin = `RELAY_SHA256` of source.py),
      then `gl_session.reach_service_mode` (already in service mode = nothing to do; normal mode = temporary service
      mode) with `REACH_LIMIT_S` 90 s (its sleep raises `GiveUp` at the limit or on Stop), its states as `receive`
      lines (phase `preparing`, `waiting_link` for `waiting_usb`; message = state, detail = last text), then
      `AdbLiveSource(find=service_finder(...), switch_share=True)`; `service_finder` pins via `Adb.find_goggles` and
      wraps in `ServiceGoggles` (adb = `find_adb()` = SHRAMKO_ADB, the app's). Any failure = `UdpLiveSource()` as
      before + one `receive` line, message `usb_fallback`, detail "Receiving over the USB network (RNDIS) as before:
      <why>". Tile log lines go to the app's log (`share_switch.run_log` re-pointed in the helper process, no gui/
      edit). DUML links opened on the way are closed (`TrackedUsb`). `TeeSource` forwards `wait_key` / `waiting_key`
      / `stopped_key` to the source. Guard, stdout framing, SIGUSR1/2: unchanged.
- [x] `build_app.sh`: copies `tools/goggles-recv/lvrelay/dist/ggl_lvrelay` to
      `Resources/upstream/tools/goggles-recv/lvrelay/dist/` (= `relay_path()` in the app, not frozen) only when its
      shasum equals the pin read from source.py; otherwise a WARNING and no copy. Block run in Git Bash 3 ways
      (missing / other bytes / pinned): 0, 0, 1 copies. `check_core.py`: every `ggl_lvrelay` under Resources must
      be exactly where `relay_path()` looks and pass `relay_problem`; prints whether the relay is in.
- [x] `macos.yml` app job: step before Build runs `build.sh` with the runner's NDK 26.3.11579264 (r26d), prints the
      SHA-256, never fails the job; no new action, no secret, no permission.
- Tests: `pytest -q mac-app/backend/tests/test_gl_receive.py tests/test_mac_app_contract.py` 35 passed (receive 18 =
  8 old + 10 new); `python -m unittest -q` in mac-app/backend/tests 151 OK (6 skipped); with test_mac_codesign,
  test_mac_fixture_generator, test_mac_package 77 passed; ruff: All checks passed.
- NEG (neg_control.py, `-k ServiceMode`): old code a052b1ab 10 failed (NEG OK); mutant `switch_share=False` 2 failed
  (the tile tests; NEG OK); mutant "Fatal/GiveUp re-raised instead of fallback" 3 failed (NEG OK).

### Not verified (service mode stage)

- No Mac, no goggles, no CI run: reach on macOS from the receive helper, adb exec-out of the relay through the app's
  adb, the tile switch, the 90 s limit against a real power-on.
- Whether the runner has NDK r26d under `$ANDROID_HOME/ndk/26.3.11579264` and whether a macOS-built relay has the
  pinned SHA-256 (built on Windows so far): the first CI run of the app job prints it.
- A failure inside `AdbLiveSource.open()` (push refused, relay damaged) ends the session as an error, no fallback
  then (the choice is made once, before the session starts).
- Whether RNDIS still works after a reach that failed half-way (DUML links are closed, the device itself not reset).

## Not verified

- Nothing Swift is compiled (no toolchain on Windows): first macOS CI run will tell.
- No Mac, no goggles: the USB link on real hardware, what a goggles unit holds (one picture? SPS with every IDR?),
  whether AVSampleBufferDisplayLayer shows it without timing, latency, CPU, the remux on a real recording.
- The send tab shows no reason when its Start is off because this tab receives (the receive tab says it).

## Cost notes

- 2026-12-18 Mac tab worker: most turns went to reading the Mac app and player-recorder APIs before choosing the
  design (player-recorder alone is ~4000 lines); one turn to a contract test that pins which Swift files may start
  a process (found only by running it). A line in docs/agent-map.md "new Swift file that runs Process() = update
  tests/test_mac_app_contract.py" and a one-paragraph player-recorder API summary would have saved 3-4 turns.
- 2026-12-18 service-mode worker (~25 turns): most went to reading the reach / Adb / session / Swift-parse contracts
  to pick status lines the app already knows; the mutation NEG needed a temp commit (GIT_INDEX_FILE + commit-tree)
  because neg_control.py takes only a ref. A `--mutant FILE` option in neg_control.py would save 1-2 turns.
