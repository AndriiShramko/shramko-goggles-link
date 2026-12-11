# N3 analog video: the OpenDJI / AnalG3N foundation and our path to a live picture

Status note for release agents (owner, 10.12.2026). There is already an open, free
foundation for analog video on the DJI Goggles N3. Do **not** rebuild it from scratch.
Read this before planning any N3 analog work or release.

## The two upstream projects

| Project | Link | License | What it gives us |
|---|---|---|---|
| **OpenDJI** (LAP87) | https://github.com/LAP87/OpenDJI | **MIT** | N3 ADB root on fw `01.00.0900` (Live): the `dji_blackbox` DUML `cmd_set 0x19 / cmd_id 0x31` RCE + auto-root to `u:r:su:s0`. The goggles' **internal Sparrow2 5.8 GHz radio as an SDR**: raw 2x2 MIMO I/Q straight out of `RXDFE2/3`, **no external receiver**; band 4 widened to 5470.5–5969.5 MHz; DIGITAL↔ANALOG switch < 100 ms; channel scanner 47/67. All volatile (no flash writes), RX-only (`TXDFE` hard-blocked). Runs on Linux and Windows (libusb-win32 + WSL2). |
| **AnalG3N** (yi5 / 0x796935) | https://codeberg.org/yi5/AnalG3N (GitHub mirror https://github.com/0x796935/AnalG3N) | **GPL-3.0** (+ MIT for unmodified OpenDJI parts) | An analog **fork of OpenDJI**. An FM/MRC demodulator on the Sparrow2 Cortex-M7, dual-antenna MRC, a 4-mode deinterlacer, an SD-card DVR, and a USB-C screen mirror. N3: board `e3t_zv300`, fw `01.00.0900`, **RAM-Only volatile mode** (`./sdr/odji_analog_start.sh`, `--stop` to revert; zero `/vendor`+`/system` writes). The one-click permanent installer is **G3-only**. |

Attribution: OpenDJI code is `Copyright (c) 2026 LAP87` (MIT); AnalG3N is by yi5 /
0x796935 (GPL-3.0), derived from OpenDJI. Never present their work as ours; keep the
notices when we reuse code.

## What is already LIVE on the N3 (fw `01.00.0900`)

- **ADB root** via the `dji_blackbox` 19/31 RCE — the same path our `orchestrator/n3_adb.py`
  uses. OpenDJI's entry point: `python3 tools/duml/exp_blackbox_rce.py`.
- **Sparrow2 SDR raw I/Q** out of the goggles' own radio (`RXDFE2/3`), 2x2 MIMO, no dongle.
- **DIGITAL↔ANALOG** radio switch (< 100 ms) + the channel scanner.

## What is still MISSING (our chance to close the N3 goal)

**A confirmed live analog video picture on the N3.** Real analog *video* decoding is
proven only on the **Goggles 3** (NTSC 5805 MHz). On the N3 only root + raw I/Q are
proven; AnalG3N's README shows G3 captures, none from an N3. So the demodulator→picture
path on the N3 (`e3t_zv300`, fw 0900) is the open gap. That is the piece we can finish.

## How this joins our work

Our repo already owns two of the three needed halves, and a tester with the exact firmware:

1. **Root / activation** — our `orchestrator/n3_adb.py` (DUML blackbox → root shell → adb)
   is the same `dji_blackbox 19/31` route as OpenDJI's. Either can bring the N3 to root;
   we do not need to invent a third.
2. **Radio → I/Q** — take OpenDJI's Sparrow2 SDR (raw I/Q on the N3) as the foundation.
3. **I/Q → picture → screen** — take AnalG3N's `sdr/fm_cvbs_demod.c` + `sdr/s2_sdr_daemon.c`
   (the FM/MRC CVBS demodulator) and put the decoded frame on the N3 display. Our
   `goggles-mods` `eyepiece_bridge` already drives the N3 `dispout → VIDEO0` path, so the
   display half exists on our side too.

Licences for the merge: OpenDJI is MIT (compatible with our AGPL-3.0). AnalG3N is GPL-3.0
(copyleft): combining its code into this AGPL-3.0 tree is fine (GPL-3.0 → AGPL-3.0 is a
one-way compatible upgrade), but keep the GPL notices and authorship (yi5 / 0x796935, LAP87).

## Concrete next steps for release agents

The N3 tester **koderkolyok runs fw `01.00.09.00`** — exactly the firmware OpenDJI/AnalG3N
list as Live for the N3. Route the trial through him (git-mail to the tester laptop, per
GOGGLES-REPO-RULES.md), one self-contained task at a time:

1. **Prove the radio half on the N3.** On the tester's N3 (fw 0900), run OpenDJI's SDR
   bringup and capture raw I/Q:
   - root: `python3 tools/duml/exp_blackbox_rce.py` (or our `--experimental-n3-adb`),
   - build + start: `./sdr/build.sh` then `./sdr/odji_analog_start.sh` (RAM-only, `--stop`
     reverts). Confirm the I/Q stream and the DIGITAL↔ANALOG switch on `e3t_zv300`.
2. **Prove the decode half on the N3.** Run AnalG3N's demodulator on that I/Q and get a
   frame onto the N3 OLED (its RAM-only mode, or our `eyepiece_bridge` dispout path). This
   is the step nobody has shown on an N3 yet — the picture is the deliverable.
3. **Record the evidence.** Screen grab / short video from the N3 + the firmware + the logs,
   saved under `goggles-logs/`, posted in Discussion #113. A live N3 analog picture is the
   confirmation the standing N3 goal waits for on the analog track.

Do not write to `/system`, `/vendor`, or the bootloader; keep everything volatile
(`/data/local/tmp`, RAM) and RX-only, exactly as OpenDJI/AnalG3N already do. The goggles
must stay usable — never a brick.