# Low-latency patches for the Eyepiece receiver (natartos PR #5 @ f51ba1d)

These patches add low-latency features to the goggles' receiver, `eyepiece_bridge`. Every patch is a normal git commit on top of natartos `f51ba1d`, made with `git format-patch`. You can apply them with `git am`, or build them with `goggles-mods/build-lowlat.sh` without changing your checkout. They modify AGPL-3.0 natartos code and stay AGPL-3.0 ([THIRD_PARTY.md](../../../THIRD_PARTY.md)).

**Status: experimental, not yet run on goggles.** The patches build with Android NDK r26d (`-Wall -Wextra`, no warnings). They were tested in the goggles simulator (`goggles-mods/sim`), and the PC side was tested against a test stand-in for the goggles. In the simulator the patched bridge also runs clean under AddressSanitizer, UndefinedBehaviorSanitizer, LeakSanitizer and valgrind (every scenario, plus malformed messages). ThreadSanitizer reports only races that `f51ba1d` already has: the exit flag set by the signal handler, and statistics read without the lock. The tested build in `goggles-mods/dist/` stays as it is, and the installer keeps shipping it.

## What each patch adds

New behaviour stays off until either the bridge is started with the option, or the PC asks for it on the connection. The PC asks only when the bridge's EP_INFO lists the feature bit, so an old bridge never gets a new request.

| Patch | Adds | Turned on by | Feature bit |
|---|---|---|---|
| 0001 | **EP_LATCH**: for each frame the display latches, the pts plus push and latch times on the goggles' clock. The PC prints capture -> latch. Dispout logging moves off the frame threads. | PC: `--latch` (CTRL op 4) | `LATCH` 1 |
| 0002 | **`-W MARGIN`, newest frame wins at the display.** At most one frame waits for the display; a newer decoded frame replaces it. The waiting frame is held until MARGIN µs before the next refresh, predicted from the display's own pops. | bridge `-W 2000` | `NEWEST` 4 |
| 0003 | **Pacing.** The receive queue lets a newer access unit replace a waiting *non-reference* picture. Reference pictures are never dropped. EP_CREDIT carries counts only (consumed, window, skipped); EP_NEEDKEY reports a broken reference chain, and the PC answers with an IDR. `-P N`: AUs in the hardware decoder at once. | PC: `--pacing 3` (CTRL op 5) | `PACING` 2 |
| 0004 | **Receive without a copy.** The AU buffer goes from the socket to the decoder. Also fixes a double free (an EP_VIDEO message with `-V`, or one too short for an AU, was freed twice), and adds `-R N` (nice for the frame threads and the threads they start, normal scheduler class, at most nice -10). | always (copy path); `-R` by option | - |
| 0005 | **`-X STEP`, scan-out window steering (experimental).** The PC sends a picture larger than the panel, tagged with EP_VIEW. Each refresh shows a panel-sized window of it, placed from the MCU head pose predicted for mid-panel. `-Y` re-pushes the current picture with a newer window. | bridge `-W 2000 -X 16` and PC `--pan ... --window-margin 2304x1296` | `WINDOW` 8 |

The patch messages use the names of the low-latency plan (summarised in issue #133):
- phase 0, measure what is not measured: 0001;
- phase 1, quick fixes: 0002;
- phase 2, the PC's native sender: `windows-native/`, not in this folder;
- phase 3, clock-free pacing: 0003;
- phase 4, scan-out window steering: 0005;
- F3: the wait for the display was not measured, and at 100 fps it was unknown. 0001 measures it, 0002 shortens it.

`mods/eyepiece/README.md` in the patched tree documents the wire protocol (`proto.h` is the reference), the options, and what is inferred about the display, especially for `-X`.

## Safety

The patches keep the receiver's safety rules. At run time the bridge writes only its files in `/data/local/tmp`. It never writes `/system`, `/vendor` or a partition, and it makes no MCU command beyond the attitude start and stop that it already sends.

The patched `-X` path never changes the decoder's own frame descriptor. It hands the display a copy, and every window is clamped inside the decoded buffer before use.

`dist-lowlat/` holds the same file names as `dist/`. Only `eyepiece_bridge` differs:
- the loader and mods are built from the same unpatched sources;
- this build reproduced `dist/` byte for byte with NDK r26d;
- `inject.sh` and `natartos_watchdog.sh` are copied from `dist/`.

## Build

```sh
bash goggles-mods/build-lowlat.sh       # SRC=<natartos checkout with f51ba1d>  NDKBIN=<NDK llvm bin>  as for build.sh
```

The script exports `f51ba1d` from `SRC` into a temporary folder, applies the patches there, and runs `build.sh` into `goggles-mods/dist-lowlat/`. That folder gets its own `SHA256SUMS.txt` and is gitignored. Building the bridge from these patches gave the same bytes as building the natartos commits they were exported from.

## Try it on goggles

Run these steps on your own goggles only, and only if you accept the risk of an experimental receiver. Recovery is the same as for the shipped receiver: the launcher's stop path, `--uninstall` for the files, and a power-off for the rest.

Two test switches choose the build. They are not user options: unset, nothing changes. They work only from a source checkout of this repository: `SHRAMKO_GOGGLES_DIST` may name only this checkout's `goggles-mods/dist-lowlat` (a folder's own `SHA256SUMS.txt` vouches only for itself), and the installed program refuses it. The program checks both before it switches the goggles to service mode: a refused value stops it there, and the goggles are not touched. `deploy()` checks them again.

```powershell
$env:SHRAMKO_GOGGLES_DIST = "$PWD\goggles-mods\dist-lowlat"   # push this folder instead of dist/
$env:SHRAMKO_BRIDGE_FLAGS = "-W 2000"                         # receiver options, checked before anything is pushed
```

`orchestrator/deploy_goggles3.py` checks `SHRAMKO_BRIDGE_FLAGS` against a fixed list before anything reaches the goggles:

| Option | Range |
|---|---|
| `-W` | 0..9000 |
| `-P` | 1..8 |
| `-X` | 1..256, needs `-W` |
| `-Y` | needs `-X` |
| `-R` | 1..10 (nice -10 at most, so the frame threads cannot starve DJI's own services; the bridge refuses more too). It applies to the receive thread (the main thread, from the first PC connection on), the decode and display threads, and the threads they start, such as the colour converters: Linux threads inherit nice. |

Anything else stops the run, and the flags are refused with the default `dist/`. The next deploy without `SHRAMKO_GOGGLES_DIST` pushes the `dist/` receiver again: the push compares hashes. Unset the variables with `Remove-Item Env:SHRAMKO_GOGGLES_DIST, Env:SHRAMKO_BRIDGE_FLAGS`.

Suggested order, one change at a time:

1. **Measure only.** Use the patched bridge without options, and the sender with `--latch`. The sender's stats line then shows `capture->latch p50 / p95`, the number the later steps should lower.
2. **`-W 2000`.** Newest frame wins. Watch the same line. `/data/local/tmp/eyepiece.log` gets a `dispout[W]` line every 600 pushes: the frames replaced in the slot and the refresh period. Tune the margin from the push -> latch numbers: EP_LATCH, or `-M` (`SHRAMKO_RX_METRICS=1`).
3. **Pacing.** Add the sender options `--pacing 3`, and `--ref-every 2` or leave it at the default. Optionally use `--capture native` for the Windows helper ([windows-native/README.md](../../../windows-native/README.md)). The stats line shows the credit, and the log shows NEEDKEY -> IDR.
4. **`-X 16` (with `-W`).** Use the sender with `--pan PPD --window-margin 2304x1296`. Head-tracked desktop only. If the picture is wrong (shifted colours, black), stop. The README in the patched tree lists what to look at in the `dispout[X]` lines.

## Files

| File | Commit message (first line) |
|---|---|
| `0001-...patch` | eyepiece: EP_LATCH display latch reports, dispout logging off the hot threads |
| `0002-...patch` | eyepiece: -W newest frame wins at the display |
| `0003-...patch` | eyepiece: pacing - newest-wins receive queue for disposable frames, credits |
| `0004-...patch` | eyepiece: receive AUs without a copy, fix a double free, -R nice |
| `0005-...patch` | eyepiece: -X scan-out window steering for head-tracked pictures (experimental) |

Each commit message explains the change and its limits.
