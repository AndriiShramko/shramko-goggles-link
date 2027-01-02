# tinkerglass mode

Stream the PC into DJI Goggles 3 through the **PC Display** mod of
[tinkerglass](https://github.com/tinkerglass-org/tinkerglass), the browser-managed mod platform for the
Goggles 3, instead of through the receiver this program installs itself (the Eyepiece path).

| | Eyepiece path (default until now) | tinkerglass mode |
|---|---|---|
| Receiver on the goggles | natartos Eyepiece bridge, installed by this program | tinkerglass' `pcdisplay_bridge`, installed from the tinkerglass web app |
| Each start | DUML adb enable, SELinux permissive (one byte through `/dev/mem`), `/vendor` remounted rw, files pushed, loader injected, watchdog in `/data/local/tmp`, `adb forward` | a `Launch` on tinkerglass' control link; nothing written, SELinux stays enforcing, no adb |
| Transport | TCP 42420 over `adb forward`, protocol EP v1 | tinkerglass' own USB video interface (WinUSB, no driver step), bridge protocol v4 |
| Head tracking | the bridge switches the MCU stream itself | tinkerglass' hub owns the MCU stream (stopped on every exit path) |
| When the PC goes away | the watchdog restores stock | the bridge ends with its client (Quit, or 5 s of silence); the goggles' UI comes back by itself |
| Codec | H.264 | H.264 (the bridge also takes HEVC; not used yet) |
| PC side | everything: capture, encoders, autotune, guards, opentrack, 360 player, 360 sites, latency probe | the same, unchanged |

Both receivers come from the same code line: the Eyepiece bridge this program ships is natartos PR #5 by zuim;
tinkerglass' PC Display is its continuation by the same author.

Before anything else, plainly:

- **Firmware 01.00.1600 only.** tinkerglass is validated on that firmware only.
- **tinkerglass stays on the goggles.** You install it yourself from its web app, and it stays there (in
  `/vendor/tinkerglass` and `/data/tinkerglass`, `/data/vendor/tinkerglass` before 0.3.0) until you uninstall it from that web app. This program
  installs and removes nothing of it.
- **tinkerglass up to 0.4.0.** This mode speaks its control protocol 1. The next tinkerglass (its main, commit `225afd69`,
  not released on 31.12.2026) speaks protocol 2 and has other USB interfaces. On goggles that run it this mode stops with
  one sentence, starts nothing on them and says what works today: tinkerglass' own PC Display. An update of this program
  is coming.

## Setup (once)

1. Goggles 3 on firmware **01.00.1600** (the firmware tinkerglass is validated on; others are "unknown" there
   and the web app warns before it changes anything).
2. If this program's Eyepiece path ran on these goggles before, remove its files first:
   `python shramko_goggles_link.py --uninstall` (or `ShramkoGogglesLink-Setup-<version>.exe --uninstall`).
3. Open the tinkerglass web app in Chrome or Edge: <https://tinkerglass-org.github.io/tinkerglass/app/>,
   **Connect**, **Install** with *PC Display* ticked (the default). If the web app also offers to only try it, choose
   *Install*: a try cannot switch the goggles into the tinkerglass USB mode this mode needs.
4. In the web app switch on **Start automatically at power-on**. Without it, after each power-on of the goggles
   press **Start** in the web app (or `./tg start`) before streaming.
5. Close the web app's tab before streaming: its own PC Display panel and this program cannot use the video
   interface at the same time.

Recovery, should anything go wrong on the goggles: turn tinkerglass off in *More → tinkerglass settings*, or in its
web app turn off **Start automatically at power-on** and switch the goggles off and on (they start as usual, without
mods). Details: tinkerglass' `docs/safety.md`.

## Use

```
python shramko_goggles_link.py --tinkerglass
```

The console version only, for now: the program window (`--gui`, the default start on Windows) refuses the switch
with one line. Every stream option is meant to work as before (`--fps`, `--encoder`, `--monitor`, `--preset`,
`--play360`, `--web360`, `--latprobe`, …); not verified on goggles with tinkerglass: here they have run only against
the stand-in bridge (`tests/fake_tg_bridge.py`).

The mode is never chosen automatically. Without the switch the guard of #170 applies
(`orchestrator/tinkerglass_guard.py`): the program's own path (the picture, `--uninstall`, `--scan-report`, console or
window) stops before its first adb query or DUML packet when the goggles are in tinkerglass' USB mode, and its text
says how to go on. An adb enable would switch that mode off, and the two receivers must never act on the same goggles.

One device: the mode uses the one goggles in tinkerglass' USB mode on USB, or the one `--goggles <name>` names
(Goggles 3 and Integra share 2CA3:0020 and one USB serial, so nothing is taken because it fits). With two of them
and no name, or two that answer to the name, it stops with one line that lists them and opens nothing. On Linux and
macOS the name is the whole USB product string (any case) or `<bus>-<address>` as that line shows it, never a part
of a name. Every interface it opens (control 1, video) belongs to that
device; on Windows an interface counts only when its PnP parent is that device's node.

On the goggles: **Back** ends PC Display (the program then ends too), **OK** recenters head tracking. The program
knows Back from the bridge's last log line, and when that line is lost, from tinkerglass' status (PC Display no
longer runs while the goggles stay on USB); with no answer there it stops after the second such end in a row. It
never starts PC Display again over the goggles' own screen. Launches that do not bring the picture up stop the
program after the third in a row. On the PC: close the window or press Ctrl+C. Head tracking goes to opentrack on UDP 4242 as before.

The sender alone: `python eyepiece-pc/eyepiece_pc.py --transport tinkerglass --headtrack` (the default stays
`--transport eyepiece`).

## How it works

```
PC                                                     Goggles (tinkerglass session)
 control 1 (ff/54/02)  Hello(PC_APP) ─────────────────► core.link
                       Launch pcdisplay -1, replace ──► core.menu launch.req ─► pcdisplay_bridge -b -1
                       ◄─────────── Launched(pid, ready)                         (ready = serves video)
 video (ff/54/03)      Ping ──────────────────────────► (opens the bridge's session)
                       ◄───────────────────────────────  Info(version 4, 1920x1080, hw decoder, caps)
                       Configure(id "1", H.264, mono) ─►
                       ◄───────────────────────────────  ConfigureAck("1", 0)
                       Control(headtrack on), Video…, Ping/s ─►
                       ◄───────────────────────────────  Pose 100 Hz, Pong, Frame per shown picture, Log
                       Control(quit) ─────────────────► bridge exits, the goggles' UI comes back
```

| File | Role |
|---|---|
| `eyepiece-pc/tg_wire.py` | the two wire formats, no protobuf runtime (checked against protoc in `tests/test_tg_wire.py`) |
| `eyepiece-pc/tg_usb.py` | one device (`choose()`), its interfaces by class/subclass/protocol: WinUSB through SetupAPI on Windows, PyUSB elsewhere, TCP for tests |
| `eyepiece-pc/goggles_link.py` | control client, handshake, `TgLink` (socket-shaped), `TgProto` (ep_protocol's functions), `TgReader` |
| `eyepiece-pc/eyepiece_pc.py` | `connect_goggles()`; `session()` and `reader_loop()` use whichever link it returns |
| `orchestrator/tinkerglass_mode.py` | the switch, presence (`tinkerglass_guard`'s detection), the heat/battery probe over the control link, texts |
| `shramko_goggles_link.py` | `--tinkerglass`, `tinkerglass_rounds()` (the guard in `reach_service_mode()` is #170's) |
| `contract/tinkerglass/` | pinned copies of tinkerglass' two `.proto` files |

Heat and battery pause, read through the control link (`ReadFile`), with the Eyepiece path's limits
(`deploy_goggles3`):

- **Battery** (pause at 7 %, warning at 15 %): the pack's report that `dji_sys` logs about every 2 s
  (`real_soc:51,bat_on_charge:1,…,temperature:230`), searched backwards from the end of
  `/blackbox/system/system.log`. While the picture streams the log grows by tens of KiB a second, so tgd's own
  64 KiB window (its status' `battery`) is usually empty; a report older than 30 s against the log's newest line
  is not used. Right after `dji_sys` rotates the log (at 32 MiB, about every 15 min while streaming) the report
  is taken from the end of `system.log.1`, and one probe that finds none keeps the last report for up to 60 s
  (in the first 22 min live run, before this, one probe found none and the state read *unknown* once; the
  rotated-log and keep paths are tested on the PC only).
- **Heat**: measured on a Goggles 3 with 01.00.1600 (2026-12-05): `/sys` is mounted for the session, but there is
  no `/sys/class/thermal`, `hwmon` or `power_supply` at all, so there is no temperature of the goggles to pause on
  (the Eyepiece path finds none either). The program says so once, with the battery and the pack's own
  temperature, which is shown and never used as the goggles' temperature. Should thermal zones appear, the
  Eyepiece path's heat limits apply to them.

## Tests

```
pip install pytest pyusb grpcio-tools
python -m pytest tests/test_tg_wire.py tests/test_tg_link.py tests/test_tinkerglass_mode.py
```

`test_tg_link.py` runs the product's own `session()` with the fake encoder against a fake protocol v4 bridge
(`tests/fake_tg_bridge.py`): handshake order, the first picture a keyframe, no video before the acknowledgement,
head tracking, latency from Pong/Frame, Quit at the end, Back on the goggles, refusals.

Against the real bridge built for the host (Linux): `mods/pcdisplay/bridge/build.sh host` in tinkerglass, run it
with `-p 5555 -N` (null decoder), then `TG_PIPE_TCP=127.0.0.1:5555 python eyepiece-pc/eyepiece_pc.py
--transport tinkerglass --source test --frames 600`. `TG_PIPE_TCP` takes 127.0.0.1 only: any other host is refused
with one line and nothing is sent, so the variable can never send the picture off the PC.

## Status

Not verified by the maintainer on tinkerglass hardware: we have no goggles with tinkerglass, and this mode has run
here only against the stand-in bridge (the 1.8.0 notes, "Not verified"). The two live runs below were made and
reported by mulasnet, the author of the tinkerglass support (#155), on their own goggles and PC with the code of that
pull request, before it was ported onto main.

Both live runs: tinkerglass 0.1.1 (tag `v0.1.1`, commit `eeb3281b5739`, the version its web app served), installed
from its web app with PC Display; the pinned `.proto` files are identical at that commit.

First live run 2026-12-05, one Goggles 3, firmware 01.00.1600, Windows with an NVIDIA card: `--tinkerglass`
reached `READY` with `ddagrab + h264_nvenc`; 2766 frames shown and 0 dropped by the goggles in the first minutes;
the battery probe read the live report over control 0 while control 1 streamed.

Second live run, same day, same goggles and PC (RTX 4070 Ti, primary monitor 3840x2160 at 60 Hz), about 22 min
with the simulator Uncrashed flown with a RadioMaster Boxer (ELRS BLE joystick): 52,714 frames shown and 0
dropped by the goggles, 0 display errors; PC send to the goggles' display push p50 3.3 ms, p95 4.3 ms (median of
the 3 s windows; one window 62 ms); 34 to 64 frames shown per second (the capture follows the 60 Hz monitor and
only screen changes); 20 restarts of the screen capture, each `ddagrab` failing with "Generic error in an external
library" and the picture back by itself (the Windows capture, not the tinkerglass link; a game switching
exclusive full screen is the usual cause, borderless window avoids it); a clean Ctrl+C stop, after which
tinkerglass' status showed PC Display not running and the session healthy. Not yet run: Back on the goggles, a
pulled cable, a power cycle during the picture. On the PC: the wire formats against protoc, the session against
the fake bridge, the launcher's choice and stops. Live checklist:

1. `--selfcheck` and `--list-monitors` unchanged.
2. (done once) Goggles in tinkerglass mode, `--tinkerglass`: picture within ~5 s, the `READY` line, ~100 fps sent on a
   100 Hz+ monitor, head pose in opentrack.
3. Back on the goggles: the program ends with the Back text; the goggles' own screen is back.
4. Ctrl+C and closing the window: the goggles' UI is back (at once after Ctrl+C, within ~5 s after a window
   close).
5. Cable pulled during the picture, plugged in again: the picture comes back by itself.
6. Goggles power-cycled during the picture (boot start on): the picture comes back.
7. tinkerglass stopped from the web app during the picture: the "not running" hint, the picture comes back
   after Start.
8. Without `--tinkerglass` on tinkerglass goggles (console, then the window, then `--uninstall`): the guard's text,
   no adb, no DUML packet in the log; after "Start automatically at power-on" is turned off in tinkerglass' web app
   and the goggles are switched off and on: the Eyepiece path as before.
9. The tinkerglass web app's PC Display panel open: "in use by another program".
10. A simulator (Liftoff, Uncrashed) for 10 minutes: no freeze (issue #76), `health` line present.
