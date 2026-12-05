# Integration plan for the macOS app

This draft changes nothing outside `macos-app/`. These are the interfaces it expects from shared code once the next release and the combined native backend have landed. The draft will be rebased then, and only the adapter should need to change. Nothing here is implemented in shared files, and no owner is asked to adopt these names as they stand: they are the app's side of a contract to be agreed.

## Ownership boundary

| The app owns | Shared code owns |
|---|---|
| Window, controls, diagnostics and build identity | Screen capture and encoding (the combined native helper and FFmpeg fallback) |
| Source list and the user's explicit source choice | Mapping a source choice to capture, and refusing one it cannot honour |
| One typed request per Start (`SessionRequest`) | Sender session, Eyepiece transport, receiver INFO check and telemetry |
| One supervised child process group: start, Stop, quit and cleanup | Reconnect and keep-alive policy |
| Displaying state and retaining the last statistics | USB, ADB, forwarding, receiver deployment and device safety |

The app never deploys, provisions or talks to USB or ADB. It never retries a session by itself. If the backend cannot capture the chosen window or display, the session should fail visibly. The backend should not silently switch to another source, and the app should not either.

## Dependencies

| Upstream work | What the app needs from it |
|---|---|
| Next release (1.3.0 safety release, PR #43) | The settled shared sender structure and device-safety rules to rebase onto. A future live mode in this app stays behind whatever explicit, sender-only entry point that release defines. |
| Combined native backend: PR #13 (@kot-ezhva) helper with SGLF framing | A sender command line the adapter can call with a source, frame rate, bitrate and session length, and a device-free Simulation or test transport. |
| SGLF records from `macos-native/sgl-capture.swift` (@JF-Belanger) | Nothing directly. The app reads only the sender's telemetry, never the helper's SGLF stream. Per-frame capture timing reaches the app as sender telemetry, if the sender reports it. |
| Dean's macOS launcher (`mac/goggles_link_mac.py`, `Goggles.app`, @deanpayne-rgb) | Agreement on which app is the user entry point, the bundle ID and permission identity, and packaging. Detection, deployment, forwarding and Finder integration stay in the launcher. The app can sit next to it or later be launched by it. |
| Future reconnect controller | The sender reports reconnect attempts and the final outcome as telemetry. The app only displays them, and Stop must cancel a backoff immediately. |
| Shared connector and transport ownership | One owner per session for the receiver connection and any forward. The app passes no endpoint and holds no transport resources. |

## Adapter contract

`SessionBackend.command(for:in:)` turns a `SessionRequest` into one command. Today `SimulationBackend` calls `simulated-backend.py`. The integrated adapter would call the combined sender instead. These are the app's current assumptions:

**Request.** Source is the test pattern, a CoreGraphics display ID or a ScreenCaptureKit window ID (from the app's source list). Frame rate is 60 or 100. Bitrate is 1 to 100 Mbit/s. Length is continuous, 1 to 300 seconds or 1 to 30,000 frames. If the combined sender selects displays by index or does not support windows, the adapter has to map IDs with fail-closed checks, or the app has to hide unsupported choices. This needs agreement.

**Process.** The backend and its helpers stay in the process group the app creates. Stop requests graceful termination with SIGTERM, escalating to the group after five seconds if required. Exit status 0 with a matching completion record means a finite session completed. Stdout and stderr share one pipe. Stdin defaults to `/dev/null`. The Simulation adapter instead gives stdin a dedicated pipe whose EOF tells the fixture that its supervisor exited. The shared sender's behavior after abrupt app exit still needs agreement.

**Telemetry.** One JSON object per line on stdout. Other lines are diagnostics. Lines over 8 KiB are dropped. Unknown fields are ignored and all fields are optional except `event`.

In this draft Capture FPS is intentionally blank. Encode and send FPS count synthetic payloads, bitrate uses their byte count over time, timing measures scheduled slots through local writes, and FRAME reports count fixture acknowledgements. Source discovery lists displays and windows without capturing them. The fixture has no encoder, Eyepiece, network streaming, USB or hardware path. Earlier native-sender results do not apply.

| `event` | Fields the app reads | Meaning |
|---|---|---|
| `ready` | `elapsed_seconds` | The session is streaming. Expected within 20 s of start. An `encoder` record with `encode_fps` > 0 also counts. |
| `receiver` | `fb_w`, `fb_h`, `version`, `decoder` | Receiver information (simulated peer here) |
| `encoder` | `capture_fps`, `encode_fps`, `avg_capture_fps`, `avg_encode_fps`, `latency_ms`, `latency_p95_ms`, `repeated_frames`, `skipped_frames`, `missed_slots`, `elapsed_seconds` | Latest capture and encode sample, plus averages |
| `transport` | `send_fps`, `bitrate_mbps`, `average_mbps`, `peak_mbps`, `sample_seconds`, `sent`, `frame_reports`, `dropped` | Latest send sample and session counters |
| `session_average` | `send_fps`, `average_mbps`, `peak_mbps`, `sent`, `frame_reports`, `dropped` | Final session averages, also sent after Stop |
| `sender_complete` | `sent`, `frame_reports` | Finite session result, before a successful exit |
| `sender_error` | `message` | A user-facing reason for a failure |
| `disconnected` | `message` | The receiver connection was lost. The app stops the session and shows Disconnected. |

`receiver`, `encoder`, `transport`, `sender_complete` and `sender_error` follow the JSON telemetry in PR #11. `ready`, `session_average` and `disconnected` are proposed additions. A record with an unknown `event` is shown as a diagnostic. If the combined sender uses different names, only the adapter's `interpret` function changes.

## Rebase checklist

1. Rebase `macos-app/` onto the main branch that contains the release and the combined backend.
2. Add an adapter for the combined sender beside `SimulationBackend`. Keep the Simulation fixture as a test backend, or replace it with the sender's own device-free mode once one exists.
3. Gate source types, rates and lengths by what the sender reports it supports.
4. Repeat `macos-app/test.sh` and the interactive Simulation checks. Check the real stream independently with `macos-native/validate.py` using a pinned FFmpeg.
5. Any live goggles session needs the release's safety entry point, separate review and the owner's approval.
