# Analog in the goggles: two modes

Shramko Goggles Link offers analog 5.8 GHz video in DJI Goggles 3 in two ways, side by side. Open the **Analog FPV in your goggles** panel in the window and press **Check my goggles**.

| | **Temporary: gone after power-off** | **Permanent: stays in the goggles** |
|---|---|---|
| What it is | Shramko Analog FPV Link v0.4, run from this PC. Tested on firmware **01.00.1400**. | ANALOG becomes one more aircraft in the goggles' own *Select Aircraft* menu. Pick ANALOG or O4 in the goggles; no PC is needed after the install. Needs firmware **01.00.1600**. |
| Risk | While it runs, the goggles' memory is changed as the sister project describes. Everything is wiped when you switch the goggles off: they start as stock DJI. | It stays in the goggles after power-off. It writes files in `/vendor/tinkerglass` and `/data/tinkerglass`, and two small boot files in `/cache/upgrade_test`. It can affect your DJI warranty. |
| How to undo | Switch the goggles off and on. | **Remove** in the panel, or turn off **Start at power-on**. Tap **BACK** while the goggles power on to skip it once. |

If your goggles are not on 01.00.1600, Permanent says why ("needs firmware 01.00.1600; yours: X; update in DJI Fly or DJI Assistant 2; going back to an older firmware is not guaranteed") and stays off. Temporary is tested on 01.00.1400 only, so on 01.00.1600 the panel says so and offers no run button. The PC runner of Temporary is a separate download: <https://github.com/AndriiShramko/shramko-analog-fpv-link/releases> (the panel opens that page until the in-window runner is part of this build).

## Permanent mode in detail

It is [tinkerglass](https://github.com/tinkerglass-org/tinkerglass) by Zuim (AGPL-3.0-or-later; based on toolya, <https://toolya.dev>, and natartos by grom-labs) with its analog mod by MacieGx, installed from the unmodified bundle that came with this program (commit `f5042f0`, SHA-256 `d1f2f30648288a326166c221151be9229c0285ba0a90d32162fd8094b274b454`). The program refuses any other file.

**Install** (tick the box that says what is written, then **Install**):
1. The program reads the firmware and the model. It stops on anything but Goggles 3 with firmware 01.00.1600.
2. It saves a copy of the two boot files in `/cache/upgrade_test` (on the goggles in `/data/local/tmp/shramko-analog-menu/backup/` and on this PC in a backup folder with a `manifest.json`; sizes and SHA-256 must match).
3. It switches SELinux to permissive (tinkerglass needs this; it stays so until the goggles are switched off), uploads the bundle, lets tinkerglass' own `tgd` install it, starts it, waits for its health check (up to 35 s) and only then sets **Start at power-on**. If the health check fails, `tgd revert` takes it back.

**Start at power-on / Don't start at power-on** switch the boot start. **Remove** runs `tgd uninstall` from a copy outside `/vendor`, checks that `/vendor/tinkerglass` is gone and that no boot file still holds the tinkerglass start, compares the two boot files with the backup (DJI's own reader rewrites `upgrade_info` at every boot, so a change without any tinkerglass line is only reported), and removes the copy. The program's own receiver in `/vendor` is never touched, and nothing is written to `/system`, the bootloader or the radio firmware. The program never reboots the goggles.

**What stays on the goggles** while installed: the tinkerglass files above and its settings in `/data/tinkerglass` (**Remove** deletes those settings too, so the goggles are as before the install).

**This program's PC screen and Permanent.** tinkerglass starts its own USB mode at power-on, and this program does not start its PC-screen path on goggles in that mode (two programs in the goggles' display at once were never tested). For a PC-screen session, tap BACK during power-on (that start is stock DJI), or turn off **Start at power-on**. A copy of the boot files stays in `/data/local/tmp/shramko-analog-menu/` until you delete it.

**If something goes wrong.** These goggles have no recovery partition and no known way to reflash them, so everything here is built to fall back to the stock DJI menu by itself (tinkerglass' `docs/safety.md`, recovery ladder):
1. If the goggles' program crashes 3 times in 2 minutes, or the start is not healthy within 35 s, the stock menu comes back.
2. After 2 boots in a row that never became healthy, Start at power-on pauses by itself until you turn it on again.
3. Tap BACK again and again from power-on until about 25 s in: this boot runs stock DJI only.
4. With the USB cable: **Don't start at power-on**, or **Remove**, in this window.

Nothing is written to `/system`, the bootloader, the boot slot or raw partitions: those are the known ways to brick the goggles. Goggles that run tinkerglass in its USB mode make this program's other path stop on purpose; the Analog panel (or `python -m orchestrator.analog_menu boot-off --accept-risk`) is the way out.

## Command line

```
python -m orchestrator.analog_menu route|status
python -m orchestrator.analog_menu backup [--backup-dir DIR]
python -m orchestrator.analog_menu install|uninstall|boot-off|boot-on|boot-never --accept-risk [--zip PATH] [--backup-dir DIR] [--serial S]
```
Commands that write refuse without `--accept-risk`.

## Credits and licence

tinkerglass: Zuim and contributors; analog mod: MacieGx; toolya and natartos: grom-labs. Attribution "toolya — https://toolya.dev" is kept as their notice asks. Source of the bundled build: <https://github.com/tinkerglass-org/tinkerglass/commit/f5042f0e659ed44044d432cf1161fec74ce1bbb6> (see `goggles-mods/dist-tinkerglass/README.md`). AGPL-3.0-or-later. This is an independent project, not affiliated with DJI or tinkerglass.
