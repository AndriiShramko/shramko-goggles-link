# Lane 181-mac-analog: the Analog FPV panel in the Mac app (1.8.1, 18.12)

Andrii 17.12: analog for N3 and Goggles 2 "в следующий релиз и в виндовс и в мак версии". Branch
`wip/181-mac-analog` from `origin/wip/181-models` (cce3493a). No goggles, no adb, no Swift toolchain on this PC.

## Step 1: what is there today (read on cce3493a)

- **How the Mac app talks to the goggles.** `mac-app/` (Swift, SwiftUI, macOS 14) starts a Python helper,
  `mac-app/backend/gl_backend.py` (`run`, `uninstall`, `detect`), with the Python the app bundles
  (python-build-standalone, `Toolchain.command()`: `python3 -B -s -u gl_backend.py ...`). The helper imports this
  repository's core as modules from `Contents/Resources/upstream/` (`orchestrator/`, `eyepiece-pc/`,
  `goggles-mods/dist`): `goggles_usb` (pyusb + the bundled libusb), `deploy_goggles3.Adb` (the bundled adb),
  `service_mode.reach` (shared with `mac/goggles_link_mac.py`). Output: JSON lines (`gl_events.Emitter`), parsed
  by `BackendEvent.parse` / `LineBuffer`; stdin is only the parent watch. It does not bundle `gui/`, the
  PyInstaller `eyepiece-pc` exe or `shramko_goggles_link.py`. `mac/` (Python menubar port) and `macos-native/`
  (capture benchmarks) are separate; `packaging/macos/` builds the console package (job `package`).
- **Analog on the Mac today:** only `AnalogSheet.swift`, an info sheet (facts, link `.analogOnMac` = analog issue
  29). No verb, no channel, no package.
- **How the Windows panel runs the analog verbs.** `gui/analog.py` `AnalogApi` (jsapi namespace `analog`; page
  calls `open`, `check(goggles)`, `start(version, consent)`, `install(consent)`, `update(consent)`, `boot(on,
  consent)`, `stop`, `cancel`, `remove`, `usb_off`, `clean_up`, `retry_restore`, `more`; pushes `snapshot()` as
  the `analog` event). It reads the signed channel (`gui/analog_channel.py`: ed25519, `models`, writes allowlist),
  the USB list (`winpnp.usb_nodes()` -> `usb_census` -> `usb_facts`, keyed by bus name), adb identity
  (getprop), and runs one verb at a time through `gui/analog_runner.py` `Runner`: the program itself in its
  hidden mode `--analog-run <package> <verb> --json --adb ... --expect-device ...` (frozen exe, or
  `python shramko_goggles_link.py --analog-run` from a checkout), journal + lock L. The console `--cli` has
  no analog verbs of its own (only `--pause-analog` and the analog gate); the package's `analog_cli.py`
  (menu-cli/1) is what the runner executes. Windows-only parts of AnalogApi are injectable: `usb_nodes`,
  `assistant`, `reach`; `ask_model` and `guard` already work through `goggles_usb` / `tinkerglass_guard` on macOS.
- **Build and test of the Mac app.** `.github/workflows/macos.yml`: job `swift` (`swift build && swift test` of
  every package under `mac-app/`) runs on `pull_request` touching `mac-app/**`; jobs `package` and `app`
  (`build_app.sh`, Swift tests, helper tests `tests/test_mac_app_contract.py ...`, `check_app.sh`) run on
  `push` to `m-a-build-ci` and `workflow_dispatch` only. `ci.yml` runs on push to `main` and on pull requests.
  **No workflow runs on a push to `wip/181-mac-analog`.** Local commands (on a Mac): `cd mac-app/app && swift
  build && swift test`; `mac-app/scripts/check_localization.sh`; `mac-app/scripts/build_app.sh` (runs the tests
  too); helper tests `python3 -m pytest -q mac-app/backend/tests tests/test_mac_app_contract.py
  tests/test_mac_analog_bundle.py`.
- **What the Mac release ships (1.8.0 beta).** `ShramkoGogglesLink-macOS-app-1.8.0-<arch>.zip` (job `app`): the
  Swift app, `gl-capture`, the helper, the core's `orchestrator/` + `eyepiece-pc/` + receiver files, bundled
  Python, pyusb, adb, ffmpeg, libusb; and the console package `ShramkoGogglesLink-macOS-1.8.0-<arch>.zip`. No
  analog panel; the site lists Analog FPV as not listed for the Mac.

## Approach (decided here)

The Mac panel drives the SAME `gui/analog.py` `AnalogApi` (Windows' own panel), hosted by a new helper command
`gl_backend.py analog` (`mac-app/backend/gl_analog.py`): JSON request lines on stdin, the panel's replies and pushed
snapshots on stdout. Only the three Windows parts are given Mac versions: `mac_usb_nodes()` (libusb descriptors in
winpnp's node shape: bus name = product string, REV_<bcdDevice>, adb interface ff/42/01), `mac_assistant()` (`ps`),
`mac_reach()` (`gl_session.reach_service_mode`, the Mac's own service-mode path). Consent is the JSON `true` only;
unknown calls get `usage`. The runner starts `python shramko_goggles_link.py --analog-run` from the bundle (its
existing `program_command()`), so `build_app.sh` now copies `ANALOG_CORE` (gui/analog*.py, jsapi, _ed25519, the
signed built-in channel, the launcher) and `gui/ui/i18n/`. Data root: `~/Library/Application Support` (set as
LOCALAPPDATA for the shared code). The analog helper takes the instance guard: the PC screen never runs beside it.
Swift: the panel view sends the calls and shows the snapshot's row with the Windows texts (`gui/ui/i18n/<lang>.json`,
the same keys and consent texts; English and German are the Mac's languages).

Shared-code change: `gui/analog_runner.process_start_time` reads `ps -o lstart=` on macOS (no /proc there: a Mac run
never counted as live). Windows path unchanged (checked before the `nt` branch only for `darwin`).

## Status
- [x] Step 1 written (above).
- [x] Helper: `gl_analog.py`, `gl_backend.py analog`, `build_app.sh` ANALOG_CORE, runner on macOS.
- [x] Python tests: `mac-app/backend/tests/test_gl_analog.py` (25), `tests/test_mac_analog_bundle.py` (4).
  NEG vs origin/wip/181-models: NEG OK for both (the bundle file: 3 of 4 fail on old code; the 4th, "no such
  process -> None", pins kept behaviour).
  `process_names()` (ps -axo comm=) also moved into the shared runner: `tests/test_mac_app_contract.py` forbids
  `subprocess` in the helper (5 tests in the bundle file now; NEG OK, 4 failed / 1 passed on old code).
- [x] Swift, written but NOT compiled here: `GogglesLinkCore/AnalogPanel.swift` (AnalogVerb with the page's calls
  and consent keys, AnalogSnapshot, AnalogMessage, AnalogPanelState: consent gate, busy gate, consent reset on a
  new row; AnalogTexts from `gui/ui/i18n/<lang>.json`), `GogglesLink/AnalogPanelView.swift` (model + view, embedded
  in `AnalogSheet`), `BackendProcess` gained `init(command:onLine:onEnd:)`, `send(line:)`, `closeInput()` (the
  contract allows only BackendProcess.swift to start programs), `AppModel.analogCommand`, CommunityBar wiring,
  de.lproj: 2 new keys, 4 removed with the texts they translated. Tests
  `Tests/GogglesLinkCoreTests/AnalogPanelTests.swift` (9).
- [x] Python on head: helper + contract + bundle 174 passed, 6 skipped; earlier wide run (mac, analog, gui analog,
  180/181 models) 956 passed, 10 skipped, the 1 contract failure fixed since. Gates `--only G1,G2,G5,G6,LINKS
  --base origin/wip/181-models`: 5 run, 0 failed (`U:/Temp/goggles-video/181/mac/gates.log`).
- [ ] On a Mac (lead): `cd mac-app/app && swift build && swift test`, `mac-app/scripts/check_localization.sh`,
  `mac-app/scripts/build_app.sh`; or workflow `macos` by `workflow_dispatch` on this branch / a pull request
  (job `swift`). No workflow runs on a push to `wip/181-mac-analog`.
- [ ] Then: the analog banner (`row.banner`) and the row variants the page picks in JS (`goggles3_nosize`,
  `model_n3_fw`, ...) are not rendered yet (the base `analog.row.<row>` text is); Try of a non-main version and
  the report / PC-screen buttons are Windows-only for now; the Mac PC screen's analog gate.

## Not verified
- Anything on a Mac: no Swift build or test here, no macOS run of the helper, no goggles, no adb.
- Whether DJI Goggles N3 / Goggles 2 / Goggles 3 product strings on macOS match `device_profiles._name_code` as the
  Windows bus names do (tests use `Goggles3-...`, `DJI Goggles N3-...`).
- Whether `ctypes.wintypes` (imported by `winpnp`, which `usb_census` imports for `winpnp.mode`) imports on macOS
  Python 3.13 (it does on Linux CI per ci.yml's ubuntu jobs; not checked on macOS).
- Not done: the Mac PC screen does not ask `analog.pc_screen_gate` (Keep / Try facts) before Start; the instance
  guard only keeps the two helpers apart while the panel is open.

## Cost notes
- 18.12 lane 181-mac-analog: most turns went to mapping three layers (Swift app -> Python helper -> shared gui/)
  and the Windows-only seams of AnalogApi. Cheaper: an agent-map line "Mac helper = gl_backend.py, imports
  upstream/ modules; AnalogApi seams usb_nodes/assistant/reach are the only Windows parts". Two turns went to
  `tests/test_mac_app_contract.py` rules (no subprocess in the helper, Process() only in BackendProcess.swift):
  reading that file's asserts before writing Mac code would have saved them. No Swift compiler here means the
  Swift part ships unverified; a Mac runner on branch pushes (or a dispatch allowed to workers) would close that.
