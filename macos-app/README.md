# Native macOS app (draft, Simulation only)

A native SwiftUI front end for Shramko Goggles Link on macOS. This folder is a **draft for review**: it is self-contained, changes no shared files and currently runs only against a folder-local Simulation backend. It will be rebased and connected to the combined native backend (PR #13 with SGLF framing) once that lands. It has **not been tested live on goggles** and has no hardware, USB, ADB or deployment path.

What works now and what is waiting is listed below. The intended connection points are in [INTEGRATION.md](INTEGRATION.md).

| Works now (device-free) | Waiting for integration |
|---|---|
| SwiftUI window, build identity and diagnostics | Real ScreenCaptureKit capture and VideoToolbox encoding |
| Test pattern, display and application-window selection (ScreenCaptureKit source list) | Capturing the selected display or window |
| 60/100 FPS, bitrate, continuous, timed and fixed-frame sessions as one typed request | Mapping the request onto the combined sender's options and capabilities |
| Start, Stop, restart, completion, failure and disconnect states | Real receiver, Eyepiece transport and reconnect |
| One supervised backend process group with bounded startup, Stop and cleanup | Shared sender lifecycle and its terminal status |
| Telemetry display and retention, bounded log | Shared telemetry fields from the real sender |

## Requirements

Apple Silicon, macOS 14 or later, the Xcode Command Line Tools (Swift 5.10 or later) and `python3` 3.9 or later. No packages are installed. Run from a normal Terminal in a desktop session.

## Build and launch

```bash
bash macos-app/launch.sh
```

`build.sh` compiles an ARM64 app, ad hoc signs it and verifies the signature strictly. Unchanged builds reuse the signed bundle. The default bundle is under `~/Library/Application Support/Shramko Goggles Link/SwiftUI Draft/`. The draft has its own bundle ID, `org.shramko.goggleslink.swiftuidraft`, so its preferences and Screen Recording permission are separate from other development builds. Set `SHRAMKO_APP_OUTPUT_DIR` to build elsewhere or `SHRAMKO_CODESIGN_IDENTITY` to sign with a development certificate. Quit the app before rebuilding. The header and Diagnostics show the version and Git revision (`-dirty` when `macos-app/` has local changes). `bash macos-app/launch.sh --inspect` lists registered and running copies of this bundle ID.

## Simulation

[`simulated-backend.py`](simulated-backend.py) is a small standard-library fixture, not a sender. It sends synthetic payloads sized to the chosen bitrate at the chosen frame rate over a local socket pair to a simulated peer thread, which acknowledges each payload. It reports the same JSON telemetry records the real backend adapter will supply. It does no screen capture, encoding, Eyepiece protocol, network, USB or ADB access. A display or window choice is checked and passed through, then echoed in Diagnostics, but it is not captured. Simulation needs no Screen Recording permission for the test pattern. Listing displays and windows uses ScreenCaptureKit and may ask for it.

**Continuous** runs until Stop. **Timed** runs for 1 to 300 seconds with a countdown. **Fixed frames** sends 1 to 30,000 frames. Bitrate is 1 to 100 Mbit/s. Invalid values are rejected before anything starts.

Capture FPS is intentionally blank. The encode and send FPS values count synthetic payloads, bitrate measures their bytes over time, and the timing fields measure the delay from a scheduled slot through local socket writes. FRAME reports count fixture acknowledgements, and the displayed drop count is always zero. These are no measure of real capture, encoding, streaming or display latency. Previous native-sender results do not apply to this draft.

For manual recovery checks, launch with a fault injected into every Simulation session:

```bash
SHRAMKO_SIMULATION_FAULT=exit bash macos-app/launch.sh   # also: crash, disconnect, startup-hang
```

`exit` and `crash` fail after 30 frames, `disconnect` closes the simulated peer after 30 frames and `startup-hang` never reports readiness, so the 20-second startup deadline applies.

## Lifecycle

The app shows **Starting** until the backend reports readiness, then **Running**. **Stop** cancels either state. A finite session shows **Completed** only after the backend reports a matching result and exits successfully. Failure and disconnect leave Start available and keep Diagnostics and the last statistics until the next Start.

The app supervises one backend in its own process group. Start expects readiness within 20 seconds. Stop and quit request graceful termination, then force the app-owned group after five seconds. While the supervisor is alive it cleans up processes remaining in that group after a backend exit, and the final pipe drain is bounded to 500 ms. If the app exits abruptly, the Simulation fixture also exits when it sees EOF on its dedicated lifetime pipe. Only one app session can own a checkout at a time. Diagnostics keep 200 lines on screen and up to 512 KiB in `work/macos/gui-logs/latest.log`, which Git ignores.

## Device-free checks

```bash
bash macos-app/test.sh
```

This type-checks every app source with warnings as errors for ARM64, checks the Python fixtures' syntax, and runs the headless harness (`smoke.swift`). The harness covers telemetry, request validation, ownership, Stop, timeout, group cleanup, failure and restart. It exercises every source at 60 and 100 FPS and checks the exit of fixtures that record a PID. [The lifetime test](test-supervisor-lifetime.py) delivers SIGKILL to the Swift supervisor during Simulation startup and normal running, observes the backend's exit, and starts a new session afterward.

After closing the app during a session, this should print nothing:

```bash
pgrep -lf 'SwiftUI Draft/Shramko Goggles Link.app|simulated-backend.py'
```

## Files

| File | Role |
|---|---|
| `LensLink.swift`, `DemoView.swift` | App entry, window and controls |
| `Session.swift` | Main-actor session state, source list and telemetry retention |
| `SessionRequest.swift` | Typed request, validation and the `SessionBackend` protocol (kept after integration) |
| `Backend.swift` | Process supervision, telemetry records and bounded diagnostics (kept after integration) |
| `SimulationBackend.swift`, `simulated-backend.py` | Folder-local Simulation adapter and fixture (replaced or kept as a test fixture after integration) |
| `smoke.swift`, `supervisor-fixture.py`, `test.sh` | Headless checks |
| `build.sh`, `launch.sh`, `Info.plist`, `inspect-apps.swift` | App build, launch and bundle inspection |

## License

Part of Shramko Goggles Link, AGPL-3.0-or-later (see the repository [LICENSE](../LICENSE) and [NOTICE](../NOTICE)). This folder contains no third-party code. Written by [@jonkers71](https://github.com/jonkers71).
