# Analog in the goggles: two modes

Shramko Goggles Link offers analog 5.8 GHz video in DJI Goggles 3 in two ways, side by side. Open the **Analog FPV in your goggles** panel in the window and press **Check my goggles**.

| | **Temporary: gone after power-off** | **Permanent: stays in the goggles** |
|---|---|---|
| Firmware **01.00.1400** | Shramko Analog FPV Link v0.4, run from this PC. While it runs, the goggles' memory is changed as the sister project describes; at power-off everything is wiped and the goggles start as stock DJI. | Not offered: it needs 01.00.1600. The panel says so and shows your firmware. |
| Firmware **01.00.1600** | tinkerglass' analog loaded into the goggles' memory only (a RAM disk), started from this PC: ANALOG shows in *Select Aircraft* until you switch the goggles off. Nothing of it starts at the next power-on. | ANALOG becomes one more aircraft in *Select Aircraft* and stays after power-off. Pick ANALOG or O4 in the goggles; no PC is needed after the install. |
| Risk | Changes the goggles' memory while it runs (on 01.00.1600 SELinux stays permissive until power-off). On 01.00.1600 two small folders stay after power-off: an empty `/vendor/tinkerglass` and `/data/tinkerglass` (settings and log). | Writes files in `/vendor/tinkerglass` and `/data/tinkerglass`, and two small boot files in `/cache/upgrade_test`. At every power-on it starts at, tinkerglass switches SELinux to permissive until power-off. It can affect your DJI warranty. |
| How to undo | Switch the goggles off and on. On 01.00.1600 **End** stops it at once and deletes the two folders. | **Remove** in the panel, or turn off **Start at power-on**. (tinkerglass' code also skips its start when BACK is tapped during power-on; that was not tried here.) |

On firmware other than these two, the panel offers neither mode and says why; it still reads what is on the goggles, and **Remove** and **Don't start at power-on** work on any Goggles 3 firmware, so the way out never depends on the firmware. Going back to an older firmware is not guaranteed, so the panel never asks you to change it for analog. The PC runner of v0.4 is a separate download: <https://github.com/AndriiShramko/shramko-analog-fpv-link/releases> (the panel opens that page until the in-window runner is part of this build).

**Checked on real goggles (DJI Goggles 3, 01.00.1600, 13.12.2026; panel snapshots, not camera shots):**
- Permanent: after a power-off and on, the goggles started it by themselves; Status > Switch > ANALOG found the drone on R1 5658 MHz and showed its picture; picking O4 Air Unit Pro brought the digital link back.
- Temporary: ANALOG was in Select Aircraft while it ran; after a power-off and on nothing of it ran or started, the boot files were empty as before, and the two folders above were there; Remove/End deleted them. End on a running session left nothing behind.
- After **End** or **Remove** the goggles' screen was black for 3 to 10 s while the stock screen restarted, then the stock home came back by itself.

## Temporary on 01.00.1600 in detail

Tick the box in the Temporary card, then **Start in memory**. The program checks the firmware and the bundle (same pinned file as Permanent), switches SELinux to permissive, uploads the bundle to `/data/tinkerglass/uploads`, and lets tinkerglass' own `tgd commit --ram` load it into a RAM disk mounted over `/vendor/tinkerglass` (the first time, tinkerglass makes that empty folder in `/vendor` to mount on). It starts it and waits for the health check; if it is not healthy, it is ended at once. No boot file is written, no backup is needed and **Start at power-on** is never set. It refuses to run over a Permanent install.

**End** runs the same `tgd uninstall --purge` as **Remove**: it leaves the RAM disk and deletes `/vendor/tinkerglass` and `/data/tinkerglass`. After a power-off the RAM disk and its `tgd` are gone, so **End** (or **Remove**) then clears the two folders with the `tgd` from the pinned bundle.

## Permanent mode in detail

It is [tinkerglass](https://github.com/tinkerglass-org/tinkerglass) by Zuim (AGPL-3.0-or-later; based on toolya, <https://toolya.dev>, and natartos by grom-labs) with its analog mod by MacieGx, installed from the unmodified bundle that came with this program (commit `f5042f0`, SHA-256 `d1f2f30648288a326166c221151be9229c0285ba0a90d32162fd8094b274b454`). The program refuses any other file.

**Install** (tick the box that says what is written, then **Install**):
1. The program reads the firmware and the model. It stops on anything but Goggles 3 with firmware 01.00.1600, and it stops when tinkerglass is already there (a Temporary try, an install, your own tinkerglass) or an earlier one left a folder or a start line: **End** or **Remove** first.
2. It saves a copy of the two boot files in `/cache/upgrade_test` (on the goggles in `/data/local/tmp/shramko-analog-menu/backup/` and on this PC in a backup folder with a `manifest.json`; sizes and SHA-256 must match). It refuses to copy boot files that already hold a tinkerglass start, so the copy is always of the goggles without it.
3. It switches SELinux to permissive (tinkerglass needs this; it stays so until the goggles are switched off), uploads the bundle, lets tinkerglass' own `tgd` install it, starts it, waits for its health check (up to 35 s) and only then sets **Start at power-on**. If the health check fails, it is taken back with the same removal as **Remove**, and the goggles run stock.

**Start at power-on / Don't start at power-on** switch the boot start. **Remove** runs `tgd uninstall` from a copy outside `/vendor`, checks that `/vendor/tinkerglass` is gone and that no boot file still holds the tinkerglass start (always, whatever the backup says), compares the two boot files with the backup (DJI's own reader rewrites `upgrade_info` at every boot, so a change without any tinkerglass line is only reported), and removes its copy of `tgd`. When a folder or a start line of an earlier tinkerglass is left with nothing installed, or tinkerglass' `tgd` gives no usable status, the panel says so and **Remove** clears it with the `tgd` from the pinned bundle: tinkerglass' `uninstall` always strips its own start lines from the boot files (`boot_trigger_remove`). The program never writes the backed-up boot files back itself; the copy on this PC is the record they are compared with. The program's own receiver in `/vendor` is never touched, and nothing is written to `/system`, the bootloader or the radio firmware. The program never reboots the goggles.

**What stays on the goggles** while installed: the tinkerglass files above and its settings in `/data/tinkerglass` (**Remove** deletes those settings too, so the goggles are as before the install).

**This program's PC screen and Permanent.** tinkerglass starts its own USB mode at power-on, and this program does not start its PC-screen path on goggles in that mode (two programs in the goggles' display at once were never tested). For a PC-screen session, turn off **Start at power-on** first. A copy of the boot files stays in `/data/local/tmp/shramko-analog-menu/` until you delete it.

**If something goes wrong.** These goggles have no recovery partition and no known way to reflash them, so everything here is built to fall back to the stock DJI menu by itself (tinkerglass' `docs/safety.md`, recovery ladder):
1. If the goggles' program crashes 3 times in 2 minutes, or the start is not healthy within 35 s, the stock menu comes back.
2. After 2 boots in a row that never became healthy, Start at power-on pauses by itself until you turn it on again.
3. In tinkerglass' code: tapping BACK again and again from power-on until about 25 s in makes that boot stock DJI only. This was not tried on goggles here.
4. With the USB cable: **Don't start at power-on**, or **Remove**, in this window.

Nothing is written to `/system`, the bootloader, the boot slot or raw partitions: those are the known ways to brick the goggles. Goggles that run tinkerglass in its USB mode make this program's other path stop on purpose; the Analog panel (or `python -m orchestrator.analog_menu boot-off --accept-risk`) is the way out.

## Command line

```
python -m orchestrator.analog_menu route|status
python -m orchestrator.analog_menu backup --accept-risk [--backup-dir DIR]
python -m orchestrator.analog_menu install|uninstall|boot-off|boot-on|boot-never --accept-risk [--zip PATH] [--backup-dir DIR] [--serial S]
python -m orchestrator.analog_menu try --accept-risk [--zip PATH]      # Temporary on 01.00.1600; uninstall ends it
```
Commands that write refuse without `--accept-risk` (the backup too: it switches SELinux and copies files on the goggles).

In the window each panel action holds the session slot while it runs: no PC-screen session and no second panel action starts meanwhile, and closing the window waits until that step ends.

## Credits and licence

tinkerglass: Zuim and contributors; analog mod: MacieGx; toolya and natartos: grom-labs. Attribution "toolya — https://toolya.dev" is kept as their notice asks. Source of the bundled build: <https://github.com/tinkerglass-org/tinkerglass/commit/f5042f0e659ed44044d432cf1161fec74ce1bbb6> (see `goggles-mods/dist-tinkerglass/README.md`). AGPL-3.0-or-later. This is an independent project, not affiliated with DJI or tinkerglass.
