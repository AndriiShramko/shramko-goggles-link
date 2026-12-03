# goggles2-live: live check of the Goggles 2 bridge path (branch goggles2-bridge)

Date: 2026-12-02 / 2026-12-03. Owner at the goggles, agent at the PC. One live run at a time, DJI Assistant 2 closed.

## Setup

| Item | Value |
| --- | --- |
| PC | AMD Ryzen 7 5800X, NVIDIA GeForce RTX 3070 (driver 32.0.16.1742), Windows 11 Pro 10.0.26200 |
| Goggles | DJI Goggles 2, identity `E3T ZV900 AC Jun  5 2026|10:33:04`, firmware 01.13.00.00 (shown in the goggles' About screen) |
| USB | VID 2CA3 PID 0020, interface MI_04 (ff/43/01, bulk OUT 0x04 / IN 0x85) |
| Driver on MI_04 | DJI `libusb0_device` 5.0.0.7 (oem104.inf, `device_bulk.inf` from DJI Assistant 2 Consumer Drones Series 2.1.42); `C:\Windows\System32\libusb0_device.dll` SHA-256 `d2c16bd7…c3743` = goggles-bridge `VERIFIED_DLL_SHA256`. No WinUSB or Zadig binding. The previous DJI driver 4.8.13.0 (oem40.inf, `dji_bulk.inf`) stays in the driver store; "Roll Back Driver" in Device Manager restores it. |
| Other interfaces | MI_00 RNDIS, MI_02 mass storage, MI_03/05/06/07 "MIxx" nodes also on libusb0_device: all left alone, never opened |
| ffmpeg | 9.1 full build (Gyan, winget `Gyan.FFmpeg`), given to the launcher through `SHRAMKO_FFMPEG` |
| Upstream | goggles-bridge f153064 (0.3.2) in `_upstream/goggles-bridge`, unchanged |
| Fork | this branch at `16cccc9` (two commits over v1.3.1 `9413d76`) |
| Encoder | h264_nvenc, gfxcapture, `-bf 0`, VBV ≤ 56,000 bytes per frame (`check_settings` refuses anything else) |

Commands, from the fork's directory, `.venv` active, `SHRAMKO_FFMPEG` set:

```
python shramko_goggles_link.py --selfcheck
python shramko_goggles_link.py --no-update-check                                                   (no flag)
python shramko_goggles_link.py --experimental-bridge --no-update-check --bridge-seconds=30          (Virtual Flight closed)
python shramko_goggles_link.py --experimental-bridge --no-update-check --fps=60  --bridge-bitrate-mbps=16 --bridge-seconds=60
python shramko_goggles_link.py --experimental-bridge --no-update-check --fps=100 --bridge-bitrate-mbps=32 --bridge-seconds=120
python shramko_goggles_link.py --experimental-bridge --no-update-check                              (Ctrl+C after 20 s)
python shramko_goggles_link.py --experimental-bridge --no-update-check --bridge-seconds=90          (cable pulled)
```

Logs: `%LOCALAPPDATA%\ShramkoGogglesLink\logs\run-*.log` (launcher) and `bridge-*.jsonl` (every event and every outgoing control packet in hex).

## Ladder

| # | Step | Result | Owner saw | Log |
| --- | --- | --- | --- | --- |
| 1 | `--selfcheck` with goggles on USB | Lists the Goggles 2 as a bridge-layout device with the driver and DLL lines. Sends nothing (no `bridge-*.jsonl` written). | – | – |
| 2 | Launcher without the flag | Stops before touching USB: this PC has no adb, so 1.3.1 ends at "adb not found". The exact 1.3.1 "not Goggles 3" refusal text was therefore not shown live; it is covered by `tests/test_bridge_goggles2.py` (dispatch and `NotGoggles3` before any packet). | – | run-20261202-215838 |
| 3 | Flag, Virtual Flight closed, 30 s | Hint "On the goggles, open More > DJI Virtual Flight …" then "Still waiting …". No `ready`, no `streaming`, 0 frames, exit 0 after 30 s. Outgoing packets: heartbeat ×41, identity ×11, simulator mode ×31, nothing else. | Normal goggles menu, no picture | bridge-20261202-225322 |
| 4 | Flag, 60 fps, 16 Mbps, 60 s | READY in under 1 s, 2,681 frames, largest 49,346 bytes, 0 oversize, 0 guard drops, exit 0 | PC screen (a game) in the goggles | bridge-20261202-220539 |
| 5 | Flag, 100 fps, 32 Mbps, 120 s | 7,587 frames, largest 43,629 bytes, 0 oversize, 0 guard drops, exit 0 | Picture, then back to Virtual Flight | bridge-20261202-220657 |
| 5b | Ctrl+C after 20 s of streaming | Exit code 0 in 0.40 s, "Stopped. The goggles go back to their Virtual Flight screen by themselves.", no ffmpeg or python left behind | Back to Virtual Flight screen | bridge-20261202-220933, run-20261202-220932 |
| 6 | Flag, 90 s, cable pulled ~5 s at 17 s | "The USB link ended (… A device attached to the system is not functioning) … The goggles left USB (cable pulled or switched off). Waiting …", then "The goggles are back on USB." at 25 s, identity read again, "The picture is back." 3,995 frames over both sessions, largest 44,803 bytes, 0 oversize, exit 0 | Picture went, picture came back | bridge-20261203-000653 |

Totals over all streaming runs: 14,648 frames sent, largest frame 49,346 bytes (limit 56,000), oversize frames 0, frame-guard drops 0.

Outgoing control packets recorded in every bridge log (`control_send`): `00/00` heartbeat, `00/ff` identity, `0b/1a` simulator mode, nothing else. Video frames (`0b/53`) are not logged packet by packet but pass the same `GuardedTransport` allowlist and size guard. No service mode (`0x64`), no ADB, no scan, no file push: `GuardedTransport` refuses anything else before it reaches USB.

## Fix found by the live check

Run 4 at first never connected ("Waiting for the goggles on USB"). The DJI libusb0 nodes report iProduct "BULK Interface", not the goggles' bus name (`e3t`), so the strict name filter kept nothing. Commit `16cccc9`: with one DJI device on USB every libusb0 node is offered to upstream's own selector (which checks the interface class and the identity reply); with several DJI devices the nodes are matched to the chosen PnP device by the driver's `location` field or the hub port and a mismatch refuses.

## Not verified

- Goggles Integra (ZV901): no unit. Same code path, identity gate accepts it.
- Firmware other than 01.13.00.00. Upstream lists 01.12 and 01.14 as tested; 01.13 sits between them and worked here.
- AMD encoder (`h264_amf`): only nvenc was run.
- Several DJI devices on USB at once (strict selector): tests only (`tests/test_bridge_goggles2.py`, selector group).
- Oversize frames and the 3-in-10-s stop: never triggered live (largest frame 49,346 < 56,000); covered by `tests/test_bridge_goggles2.py` and `scripts/simulate_goggles2.py` scene `oversize`.
- Goggles switched off (not cable pulled) during a run; a lost link while Virtual Flight is closed on the goggles.
- Exact 1.3.1 "not Goggles 3" refusal text on the console (adb missing on this PC, see step 2).
- Runs longer than 120 s; thermal or memory behaviour over an hour.
- Audio, head tracking: not part of this path.
- Linux / macOS: the bridge path is Windows only (`check_settings` requires it).

## Reworked branch: live check

For the author, on `intake/pr-73`, with only his Goggles 2 on USB. Fetch the branch, run
`scripts/fetch_upstreams.ps1` (pinned commit), then:

1. `python -X utf8 shramko_goggles_link.py --selfcheck --experimental-bridge`. Send the output, plus `python --version` and `pip show pyusb`.
2. Goggles on, Virtual Flight closed: `... --experimental-bridge --bridge-probe`. Send the output.
3. Open More > DJI Virtual Flight: `... --experimental-bridge --bridge-probe` again. Send the output. (Steps 2 and 3 show what the goggles answer to the identity request in each state.)
4. Virtual Flight open: `... --experimental-bridge --bridge-seconds=60`. Is there a picture on the goggles (yes/no)?
5. Start again without `--bridge-seconds`, after a minute press Ctrl+C. Do the goggles show their Virtual Flight screen again by themselves (yes/no)?
6. Start again, pull the cable for 5 s and plug it back. Is the picture back by itself (yes/no)?
7. With DJI Assistant 2 open, start again. Expected: Assistant stays open; either the picture runs or the message "Close DJI Assistant 2, then start again". Which one?
8. Only with a second DJI device at hand (a remote controller is enough): plug it in and start. Expected: the refusal "Unplug the other DJI device". Skip otherwise.
9. At the end: unplug 10 s, plug back, open the normal menu and Virtual Flight without our program. Everything as before (yes/no)?

Send back the console text of every step and all `bridge-*.jsonl` and `run-*.log` files of the session.

Not asked: testing an Integra, filming the eyepiece, provoking the oversize stop, going above 32 Mbit/s, changing firmware or settings, running DJI Assistant updates, binding any driver, running as administrator, plugging in a Goggles 3.
