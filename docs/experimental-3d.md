# Experimental: stereo 3D in DJI Goggles 3 (`--experimental-3d`)

Off by default, console only, Windows, Goggles 3 only. With `--experimental-3d` the goggles show the **left half
of the PC screen to the left eye and the right half to the right eye**, each stretched back to 16:9
(1280x720 per eye at 59.9 Hz). A game or 3D tool that draws "half side-by-side" (both eyes next to each other,
each squeezed to half the width) then appears in real stereo 3D.

It uses DJI's own 3D display mode, the one the goggles' video player uses for a side-by-side 3D video. Nothing is
written to the goggles' storage: the 3D mode lives in RAM and the goggles leave it when the program stops (and in
any case at power-off).

Tested on one set of DJI Goggles 3 (firmware 01.00.1400), Windows 11, RTX 5060 Ti, a 4K 60 Hz monitor, with the
FPV simulator **FPV LOGIC** (Unreal Engine 5.3) through UEVR and VRto3D.

## How it works

**In the goggles** (receiver option `-3`, `goggles-mods/patches-3d/`): DJI's player, read from the goggles' kernel
log while it showed a 3D video, does this, and the receiver does the same in the same order:

- enter: open both display outputs (VOP0, VOP1), set display timing `1901` (1280x720 at 59.9 Hz) on both, port 7 on
  VOP0 and port 3 on VOP1, then take the video plane of each and crop the left half (VOP0) and the right half
  (VOP1) of the 2560x720 picture. The kernel itself then restarts the Iris display chip of the left eye and the
  panels in 3D mode.
- leave: give the planes back, ports off, timing `res 0` (the display's own) on both outputs, as the stock
  `DisplaySink::deinit` does.

**On the PC**: the stream is 2560x720 at 60 fps (DJI's 3D timing runs at 59.9 Hz, not the 100 Hz of 2D), the whole
screen stretched into it. While streaming, the monitor's desktop goes to 2560x1440 when the monitor offers it: 16:9,
and each half has exactly the 1280 columns an eye shows (only the rows are halved). The monitor keeps its own
signal, as for the 1920x1080 switch.

Three things that were found on the way and are handled:

1. **Order at the start.** The launcher restarts DJI's UI program, which sets the Iris chip up a few seconds later
   (firmware load, then HDR on). If the switch to 3D comes before that, the left eye goes black after a second.
   The start therefore waits (read only: the goggles' kernel log `/blackbox/system/kmsg.log`) until that set-up is
   done, then starts the picture.
2. **The display's queue.** Each output queues up to 6 frames. At 60 fps into 59.9 Hz the queue never drains, so
   one burst of frames would add up to 83 ms for the rest of the session. The receiver pushes a frame only while
   each output holds at most 3 waiting frames (`EYEPIECE_3D_QUEUE`, 1 to 5, set by the launcher; override with
   `SHRAMKO_3D_QUEUE`). Measured with FPV LOGIC: a limit of 2 dropped 1 to 2 frames a second (judder in fast
   moves), 3 dropped none after the first seconds; display latency p50 9.5 ms, p95 17 ms.
3. **Getting back to 2D.** A receiver that is killed would leave both outputs at the 3D timing until power-off.
   `eyepiece_bridge -2` puts every output that is still at timing 1901 back to the display's own timing (DJI's own
   call when it leaves 3D). A small shell loop on the goggles runs it as soon as no receiver runs any more (also
   when the dead-man watchdog ended it with the PC gone), and the PC's stop reads `/proc/display/timing` and
   repairs if needed. Measured: after a hard kill the display was back in 2D within 0.5 s.

## Build the 3D receiver

The 3D receiver is built from source like the normal one (natartos `f51ba1d` + the shipped fix + `patches-3d`):

```bash
S3D=1 bash goggles-mods/build.sh        # writes goggles-mods/dist-3d/eyepiece_bridge and its SHA256SUMS.txt
```

With NDK r26d the result is byte for byte the same on every machine. `--experimental-3d` refuses to start without
it. The normal install (`goggles-mods/dist/`) is not changed; the next run without the flag puts the normal receiver
back.

## Try it with a test picture

```bash
python -X utf8 shramko_goggles_link.py --cli --experimental-3d
```

Show a side-by-side picture full screen on the main monitor: the left half must reach the left eye, the right half
the right eye, a circle drawn squeezed to half width must look round in the goggles. Ctrl+C ends it; the goggles go
back to 2D by themselves.

## Play a game in 3D (Unreal Engine 4/5 games)

Most games cannot draw side-by-side themselves. For Unreal Engine 4.8 to 5.4 games, **UEVR** (praydog) renders the
game with two cameras as for a VR headset, and **VRto3D** (oneup03) is a SteamVR driver that shows that stereo pair
as a side-by-side window on the monitor, which this program then sends to the goggles.

Setup, once:

1. Install **SteamVR** from Steam.
2. Download **VRto3D** (release `VRto3D.zip` from https://github.com/oneup03/VRto3D/releases) and copy its `vrto3d`
   folder to `Steam\steamapps\common\SteamVR\drivers\`. Start SteamVR once (it writes
   `Steam\config\vrto3d\default_config.json`), close it, and set in that file:
   `"output_mode": "SbS"`, `"render_width": 1280`, `"render_height": 1440` (one half of the 2560x1440 desktop per
   eye; 1280x720 per eye gave visible moire on fine patterns).
3. Download the **UEVR nightly** (https://github.com/praydog/UEVR-nightly/releases) into a folder of its own.
   UEVRInjector needs the **.NET 6 Desktop Runtime** (`winget install Microsoft.DotNet.DesktopRuntime.6`); without it
   only a small notice window appears.
4. After the first injection, in `%APPDATA%\UnrealVRMod\<game process>\config.txt` set `UI_FollowView=true`: the
   game's menu then stays in front of the view (else it can end up outside the picture).
5. In the game: borderless or windowed, HDR off, frame generation off, motion blur off.

Every time: close the game and SteamVR, then

```powershell
powershell -ExecutionPolicy Bypass -File scripts\experimental_3d_game.ps1 -Uevr C:\Tools\uevr `
    -GameDir "C:\Program Files (x86)\Steam\steamapps\common\FPV LOGIC" -GameExe FPVLOGIC.exe `
    -GameProcess FPVLOGIC-Win64-Shipping
```

It starts, in this order (the order matters): this program with `--experimental-3d` (desktop to 2560x1440), SteamVR
(its 3D window takes the desktop's size at its start), the game from its folder (Steam's launch chooser would hide
behind the 3D window), UEVR into the game (Windows asks for administrator rights), and finally Ctrl+F8.

While playing:

- do not click into the picture: the 3D window can take the keyboard; then press **Ctrl+F8** twice, or Alt+Tab to the
  game
- **Ctrl+F3 / Ctrl+F4**: less / more depth; **Ctrl+Home**: VRto3D menu; **Insert**: UEVR menu
- UEVR's red warning about "hardware-accelerated GPU scheduling" is a performance hint only

To end: close the game, close SteamVR, then Ctrl+C in the program's window.

## Limits

- One picture per eye is 1280x720 at 59.9 Hz: DJI's 3D mode, not the 1920x1080 at 100 Hz of 2D.
- The game is drawn twice; a slower PC may not hold 60 fps.
- Games with their own "VR goggles" mode that shows a flat virtual screen (Liftoff's XR goggles mode) give a small
  flat window, not stereo. Unity games do not work with UEVR.
- Only Windows, only the console, only Goggles 3 firmware 01.00.1400 is tested.
