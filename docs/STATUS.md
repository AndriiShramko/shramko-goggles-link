# Status

Updated: 2026-12-02, version 1.3.1 (released 2026-12-02); 1.3.0 released 2026-12-02.

## Unreleased: automatic stock video routing

The development branch adds experimental Goggles 2 / Integra video on Windows
and macOS. Both launchers identify the goggles first: Goggles 3 uses Eyepiece;
Goggles 2 (`zv900`) and Integra (`zv901`) use stock DJI Virtual Flight. The Mac
app keeps display / window selection and zoom, and shows the actions needed.
No ADB, service-mode enable, filesystem writes or driver installation are used
on the stock video path. Unknown models and N3 remain refused.

The stock protocol is pinned to goggles-bridge `b307f4d`; upstream reports
Goggles 2 firmware 01.14 working. The owner confirmed a live picture on Goggles 2 with the earlier conservative
Mac encoder. The newer per-frame mode is locally verified with fake USB and
strict H.264 decoding; its optical results and Integra remain unverified. The
`supported` registry field stays false until broader hardware validation.

Open **More > DJI Virtual Flight** inside the goggles. On Mac use USB-A to
USB-C, with an adapter if needed. After Stop or a source/zoom change, leave
Virtual Flight and reopen it if the goggles refuse the next session. USB
reconnect waits for the same selected goggles. Built-in head tracking and idle
dimming are unavailable on this path. Every encoded frame is limited to
56,000 bytes on all platforms; no display acknowledgement is available, so the
app reports video sent rather than claiming the lenses show it.

The native Mac path now targets 40 Mbit/s and 100 fps with a per-picture byte
budget. A fitting AU passes through; an oversized source picture is retried
at higher QP and forced to an IDR, verified before output. Only after a valid
picture is available may the next source frame enter the encoder, preserving
the H.264 reference chain. Rate credits bound average encoded throughput;
the independent Python 56,000-byte guard remains. Extremely complex noise may
need spatial detail reduction for that picture, keeping 1920x1080 output.
There is no whole-stream fallback to 8/5/3 Mbit/s on this native path. Other
capture/encoder paths retain their existing recovery. Goggles 3 is unchanged.

A frame clock targets 100 encoded fps; fresh pictures still depend on source
cadence. Timer overruns coalesce instead of building a backlog. Synthetic and
real-window tests include strict ffmpeg decoding after stock packetization.
Error dialogs show recovery guidance; tracebacks stay in the separate log.

Earlier conservative encoder results (before the per-frame mode):
Local reproduction (2026-12-02): the failing Warp window generated 133,025-byte
keyframes at a minimum QP of 28 despite a 12 Mbit/s average target; at QP 40 the
largest measured keyframe was 45,555 bytes. The adjusted sender was then checked
with the real native capture helper against fake USB, in the reported order:
whole display (300 frames), Stop, Warp window (1,000 frames). All 1,300 sent
frames decoded with ffmpeg. Maximum sent AU sizes were 41,463 and 47,413 bytes;
the window run included ten keyframes. This verifies capture, adaptation,
packetization and source switching locally, not the physical goggles' display.
More detailed sources may need stronger compression to stay within the limit.

Live result (2026-12-02): the owner confirmed that the picture appears in
connected DJI Goggles 2 with this Mac build after the keyframe-size fix. The
app's live log also recorded 1,782 sent frames without oversized frames or
sender drops before macOS interrupted the selected window capture. That
transient capture interruption now has two bounded encoder-only reconnect
attempts; a missing window still asks the owner to choose another source.
Firmware version, optical frame rate/latency, long-session stability and the
Windows stock-video path remain unverified. The registry remains experimental
until those broader checks are complete.

Mac source/zoom selection is locked while streaming and while the previous
sender is cleaning up. Other source tiles are dimmed with a Stop instruction;
selection and zoom become available again after Stop completes. An asynchronous
source refresh cannot replace the active selection or its preview. This avoids
showing one selected source while an older Virtual Flight session still runs.

The released installer and the historical results below still describe 1.3.0.

## In short

**Works today on DJI Goggles 3:** the PC screen shows inside the goggles over the USB cable, 1080p, 50 or 100 frames per second (89 per second sent on average in a 640 s check at the 100 target), with head tracking forwarded to opentrack. One file, `ShramkoGogglesLink-Setup-1.3.1.exe`, does everything and needs nothing else installed. Since 1.3.0 the program works only with Goggles 3: other models are refused before any command is sent to them.

- Download (e-mail gate): https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/
- 35 s demo: https://youtu.be/kaMC9F0RkKg

**DJI Goggles Integra / Goggles 2 / N3:** not supported. 1.3.0 lists them and leaves them alone. The Integra / Goggles 2 path is designed (see [ARCHITECTURE.md](ARCHITECTURE.md)) but not built or tested yet.

## What 1.3.1 changes

Small release on top of 1.3.0; the 1.3.0 guards and the way into service mode are unchanged. Full list: [release notes](releases/1.3.1.md).

- What users get: only one copy runs at a time (a second start says so and touches nothing; `--uninstall` waits for the running copy); the processor encoder (x264) sends one slice per frame in the High profile (issue #48), with `--x264-threads`; a once-a-day notice when a newer version exists (`--no-update-check` switches it off); the goggles buttons can be held during the picture with the experimental key `--goggles-buttons`, off by default.
- Checked live on 2026-12-02 from the PC on one Goggles 3 (firmware 01.00.1400): second copy, `--selfcheck` and `--uninstall` beside a running copy, a 2 min x264 stream, the update check with and without a network, button presses and Back sent from the PC with the grab on. On the released file itself (run 3): the default start without the key (receiver started without `-b`, 60 s of picture, normal Ctrl+C), a second copy, and the start with `--goggles-buttons` (the notice comes before the receiver is installed, 5D presses open no menu, a short Back ends the program with code 0). Report: `docs/wip/p131-g8.md`.
- Seen without the key (presses sent from the PC): 5D down and up opened no DJI menu over the picture; Back held 2 s stopped the picture, and the program set the receiver up again and brought the picture back about 35 s later.
- Seen once, as an observation: a copy started as administrator showed the picture, and a normal copy started beside it said "already running" and ended with code 3 without a single adb or USB step. The Windows administrator prompt was not part of the check: the test did not handle it, and who accepted it is not recorded.
- Not verified: finger presses and the power button, with or without `--goggles-buttons` (every press was sent from the PC); a short Back without the key; a start from goggles just switched on (not repeated for 1.3.1; `orchestrator/goggles_usb.py` and `orchestrator/duml.py` are unchanged since 1.3.0); the update line with a feed newer than the program; other firmware, AMD and Intel encoders, Integra, N3, macOS, Linux.

## What 1.3.0 changes

1.3.0 is a safety release. Full list: [release notes](releases/1.3.0.md); risks in one place: [How it works and safety](warnings.md).

- Other models are refused before any command. 1.2.0 sent the Goggles 3 command to other models (reported on N3).
- With several DJI devices on one PC the Goggles 3 is chosen by its name on the USB bus; the driver is installed only on its interface.
- The SELinux write is guarded: the address comes from a table of known builds or from a search that must give exactly one match; the value is read before and after, and if anything disagrees nothing is written.
- The receiver files are checked against `SHA256SUMS`, pushed under a temporary name, checked again on the goggles and only then moved in place.
- A small watchdog runs on the goggles for the whole session and puts them back to the stock state (stock `dji_glasses`, `/vendor` read-only, SELinux enforcing) when the PC goes away: window closed, program killed, or the PC's side of the link dead.
- Quitting restores the stock state, or prints how to recover if it cannot.
- Stream: late frames are dropped instead of queued, ffmpeg's error output is read continuously (in 1.2.0 a full pipe could freeze the stream), a stall watchdog restarts the pipeline, filler NAL units are removed, the PC display is kept awake while streaming, and the goggles screen is dimmed when the picture does not change for the set time (`--idle-minutes`).
- `--goggles` takes the name `--selfcheck` prints; `--uninstall` removes the receiver from the goggles.
- No question is asked at start: a short notice is shown and the program goes on. Using it means accepting the terms.
- The program does not promise a pause on heat or low battery on this firmware.

## Why 1.2.0 exists

1.1.0 passed every PC state we could think of and still showed its owner one line, `Waiting for the goggles...`, and nothing else - on two computers. The program was right: Windows did not see the goggles at all. It was useless anyway, because it did not say so and did not say why.

The cause was read out of the goggles' own logs (kernel log and boot log of each start, `/blackbox/system/kmsg.log*`, `lk_log_*`), not guessed:

| Time that night | What the goggles did | What the PC saw |
|---|---|---|
| 02:41 | switched on with no cable in (`vbus: 0`); 13 s later their USB-C port went into host role - the mode for a phone | nothing |
| 02:45, 02:52 | cable plugged into a PC; the port stayed in host role | nothing |
| 02:53 - 03:03 | nobody wore them: deep sleep for exactly 10 minutes | nothing |
| 03:03 | woke up by timer, switched themselves off and, having USB power, restarted into charging mode | all USB interfaces, but no answer to any command |
| 03:05 | switched on by the power button with the cable in: port in device role | goggles; 1.1.0 went on to the picture by itself |

Checked afterwards on purpose: with the port forced into host role while the cable to the PC was connected, the goggles did not return to device role by themselves in 75 seconds.

What 1.2.0 does about it:

- After 12 seconds without goggles it says what the PC sees right now (no DJI device at all; a DJI device that is not goggles, by name; a USB device Windows could not identify, which means cable or port; whether these goggles worked on this PC before) and what to do, in the order of likelihood. Then one line every minute. Everything goes to the log too.
- A USB device that appears while it waits and is not the goggles is named at once.
- Goggles that are on USB but silent (switched off, charging) no longer end the program after a while: it explains and keeps waiting.
- It no longer mistakes a DJI drone on another port for the goggles: DJI gives the same USB id (2CA3:0020) to several products, so the device is picked by the name it reports (`Goggles3-...`).
- Right after plugging in it waits for Windows to finish attaching the interfaces before it decides that a driver is missing.
- The version is in the file name, in the file properties, in the window title and in the first line. The file has its own icon.

1.1.0 (same day) fixed three other-PC failures of 1.0, each reproduced first: an open DJI Assistant 2 that keeps the goggles to itself; DJI's renamed USB driver (`libusb0_device.dll` since August 2023); no NVIDIA card. It also removed the need for any DJI software (Windows' own WinUSB driver is bound on the first run, one Windows confirmation).

## Tested 2026-12-02, version 1.3.0

The built installer `ShramkoGogglesLink-Setup-1.3.0.exe` (SHA-256 `e386525f59aab46b44da2a7d1c34716b15326b625976d18c1d302c677ae7926f`), sixth live check, report `docs/wip/train-1-g8-run6.md`. PC: Windows laptop with an RTX 3070; goggles: DJI Goggles 3, firmware 01.00.1400; an Integra was on the same USB in the earlier detection check. All nine items passed, and nothing of ours was left running on the goggles after any stop.

| What | Result |
|---|---|
| Stream of 640 s with no input | 89 fps sent on average, no late frames dropped |
| Program window closed | goggles back to stock in about 4 s |
| Program killed | back in 25 s |
| Program, its adb server and ffmpeg killed, cable left in | back by themselves in about 55 s |
| Program suspended | back by themselves in about 51 s; picture again 26 s after resume |
| New start after a killed one | took over from the old watchdog |
| `--uninstall`, then deploy again | receiver removed; the next deploy and stream worked |
| `--selfcheck`, `--goggles` by the printed name | passed |
| First start | asked nothing |

Earlier live checks (2026-12-01 and 2026-12-02) on previous builds are in the release notes. @wolfik958 tested 1.2.0 on Windows with a Goggles 3 on firmware 01.00.1300 (AMD GPU) and reported that it works.

## Tested 2026-11-29, version 1.2.0 (earlier)

The file that is published: `ShramkoGogglesLink-Setup-1.2.0.exe`. Every row ended with the goggles' own report of frames on their display (the `READY` line is printed only then). PC: Windows 10 22H2, RTX 4090; goggles: DJI Goggles 3, firmware 01.00.1400.

| What | Result |
|---|---|
| Goggles in stock mode (freshly restarted), new DJI driver 5.0.0.7 (`libusb0_device`) | READY in 23 s, 942 frames shown in the next 10 s |
| Goggles taken off USB for 40 s while streaming (their port switched off from inside the goggles) | "connection ended", the explanation after 12 s, picture back by itself 56 s after the port went off |
| Goggles restarted while streaming (as switched off and on with the window open) | picture back by itself in 34 s |
| Program started first, goggles invisible for 60 s (port in host role, as when they are switched on before the cable) | explanation after 12 s, picture as soon as the goggles appeared |
| Encoder forced to the processor (`--encoder=libx264`) | READY, 60 fps, 0 frames dropped by the goggles |
| Picture itself: `scripts/roundtrip_frame.py` sends test frames and reads the decoded picture back from the goggles | NVIDIA (1 slice) and x264 (17 slices) both come back complete and correct |

Tested on 1.1.0 the same day and **not repeated on 1.2.0** (they need administrator rights on the test PC to swap drivers): old DJI driver 4.8.13 (`libusb0_dji`); no DJI driver at all, WinUSB bound by the program; WinUSB already on the interface; DJI Assistant 2 open; `--restore-usb`; a temp folder with non-English letters; the SELinux address search. In 1.2.0 these branches are the same code, with one addition: before deciding that a driver is missing the program now waits about 6 seconds for Windows to finish attaching the goggles (that wait is checked in the simulation, not on hardware).

The messages for states that cannot be produced on a desk are checked with made-up USB pictures: `python scripts/simulate_waiting.py` (nothing on USB, a device Windows cannot identify, a drone instead of goggles, goggles charging and silent, goggles appearing late, no driver, interfaces not attached yet).

## Not verified, said plainly

- 1.3.0 was checked live only on firmware 01.00.1400. Other firmware is not verified with 1.3.0 (01.00.1300 was reported working with 1.2.0 by a user).
- A pulled cable and a sleeping PC were not tried on real goggles; they fall under the same watchdog rule as the killed and suspended program, which were tried.
- Refusal of other models (Integra, Goggles 2, N3) was not run on real goggles of those models; the Integra was only listed and left alone on the same USB.
- A case where the goggles are started from stock mode after a power cycle was not run.
- AMD (`h264_amf`) and Intel (`h264_qsv`) encoders were not run in the 1.3.0 checks.
- Windows versions other than the one used on the test laptop.
- Latency is not measured.

## What changes on the PC and on the goggles

PC: nothing is installed. On a PC where the goggles' control interface has no driver, Windows' in-box WinUSB driver is assigned to that one interface. `ShramkoGogglesLink-Setup-1.3.1.exe --restore-usb` gives the interface back to its previous driver; installing DJI Assistant 2 later also takes the interface back.

Goggles: service mode (ADB, root) lasts until the goggles are switched off; SELinux is set back to enforcing when the program stops and at `--uninstall`, or the recovery steps are printed. The receiver files are copied to `/vendor/natartos/` (the `/system` partition is never written); they stay there after a reboot but are only started by this program.

## Buttons (1.3.1)

Experimental, off by default. Without a key the receiver starts as in 1.3.0 (no `-b`: the goggles' buttons act on the goggles' own menu behind the picture as in 1.3.0, and there is no need to press them during the picture). Seen live without the key, presses sent from the PC: 5D down and up opened no DJI menu over the picture; Back held 2 s stopped the picture (the receiver stops by itself on a long Back), and the program set the receiver up again and brought the picture back about 35 s later. With the launcher key `--goggles-buttons` it starts with `-b`: during the picture it holds the goggles' buttons, Back ends the picture and the program on the PC ends with exit code 0; the goggles' own screen comes back in about 15 seconds (13 s and 15 s measured). Checked on real goggles from the PC with simulated presses (`sendevent`): the 5D is swallowed, Back short and held 2 s end the program normally, closing the window frees the buttons. Not tried: a finger on the buttons, and the power button during the picture (live steps H6/H7); that is why the key is off by default. Volunteers are asked to try it and report in the GitHub issues.

## Not yet

1. Integra / Goggles 2 path (goggles-bridge).
2. Latency measured end to end (not measured; do not quote a number).
3. macOS, Linux.
4. Code signing of the installer (Windows SmartScreen shows "unknown publisher": More info, Run anyway).

## Build

- Goggles side: `bash goggles-mods/build.sh` (unmodified natartos PR #5 sources, pinned in `scripts/fetch_upstreams.ps1`).
- Installer: `powershell -ExecutionPolicy Bypass -File scripts\build_onefile.ps1` (PyInstaller, spec in `packaging/`). The version is written once, as `__version__` in `shramko_goggles_link.py`; the build puts it into the file name and the file properties.
- Icon: `python packaging/icon/make_icon.py` draws `packaging/icon/shramko-goggles-link.ico` (16 to 256 px) and the 1024 px PNG.
- From source: `python shramko_goggles_link.py`.
