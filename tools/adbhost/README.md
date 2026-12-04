# Own ADB host: measure before building (low-latency plan, phase 3b)

Every picture today goes through two relays on its way to the goggles: PC loopback -> `adb.exe` (forward) -> USB -> `adbd` -> goggles loopback -> receiver. `orchestrator/adbhost.py` is an ADB host in Python that talks to `adbd` over the USB interface itself. It uses WinUSB on Windows and libusb elsewhere. It speaks the same protocol as `adb.exe`, to the same `adbd`, with the same key (`~/.android/adbkey`). With it, a sender could open the receiver's port with one process hop and one socket fewer.

**Status: a measuring tool, not part of the product.** Nothing in the sender or the launcher uses it.

Wiring it in only pays off if the bench shows a clear gain. Wiring would also mean moving the launcher's own `adb` commands (keep-alive, watchdog) onto the same connection, because only one program can hold the ADB interface.

## Bench

`bench.py` runs the same tests through both paths, against the same `adbd` service. Only the PC side differs.

```powershell
python tools\adbhost\bench.py --via server --json server.json   # through the adb server (start it: adb devices)
adb kill-server                                                  # the own host needs the interface for itself
python tools\adbhost\bench.py --via own --json own.json
adb start-server
```

It measures three things:
- **Echo:** round trips of 64 B and of a 40 KB "frame" through `exec:cat`. `cat` on the goggles sends every byte back.
- **Upload:** 40 KB writes into `exec:cat >/dev/null` for 5 s, giving MB/s and ms per frame. In own mode it also reports `write_to_okay_ms`: the time until `adbd` accepted the frame.
- **`--ep-ping`:** EP_PING round trips through the receiver's port `tcp:42420`. Use it only while the receiver runs and no sender is connected, e.g. right after `python orchestrator/deploy_goggles3.py --no-stream`. Without the launcher's keep-alive, the watchdog on the goggles stops a receiver that has no client after about 20 s (`orchestrator/deadman.py`). Start the bench right away: it runs the EP_PING rounds first (`--rounds 200` take about 3 s).

The bench runs `cat` on the goggles and writes nothing there. The goggles must be in ADB mode, and no session of the launcher may run.

## What is verified without goggles

- **Tests:** `tests/test_adbhost.py` runs against a fake `adbd`. The fake enforces:
  - separate header and payload transfers;
  - a zero-length packet after a payload of whole 512-byte packets;
  - one write in flight per stream until the OKAY;
  - checksums while the device speaks the old protocol version.
- **Auth:**
  - The token signature verifies with OpenSSL.
  - On this PC, `android_pubkey()` produced exactly the bytes `adb.exe` wrote to `adbkey.pub` for the same key.
- **Not verified:** the WinUSB transport against the goggles, the libusb transport on Linux/macOS, and the goggles' `adbd` itself (version, payload size, auth). This needs a run on goggles; the bench prints the device's banner, payload size and protocol version.
