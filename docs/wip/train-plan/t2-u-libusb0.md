# Lane t2-u-libusb0: Goggles 3 on DJI's `libusb0_device` driver are not found

Train T2 (1.4.0). Branch `t2-u-libusb0`, worktree `C:/dev/ggl-wt/t2-u`, base `dd3dda9` (`train-2`).
Brief: `C:/dev/ggl-wt/review-t2/brief16-usb.md`. Read first: `00-common.md` "## Device-safety rules", this file.

## Goal

The program reaches Goggles 3 through the DJI `libusb0_device` driver that is already installed (DJI Assistant 2
users), with no one-time USB setup and no Windows administrator prompt.

## Facts (03.12.2026)

- One DJI device on USB: Goggles 3 (`zv902`), normal mode, bus name `Goggles3-<serial>` (serial never in the repo).
  Parent `USB\VID_2CA3&PID_0020\5&1F10FE4B&0&1`; children MI_03..MI_07 on service `libusb0_device`, status OK.
- 16:08 the launcher of `dd3dda9` logged `libusb0_device.dll: no goggles interface found (5 device node(s))` and
  asked for the USB setup (admin prompt). Evidence: `U:/Temp/goggles-video/train-2/live/short/`.
- Diagnostic scripts and output: `U:/Temp/goggles-video/train-2/usb-diag/`.

## Device safety

Invariants of the fix (brief, section "Device-safety invariants"): device chosen by PnP bus name only; service
mode only for a device identified as `zv902`; no libusb0 node of possibly another DJI device gets a link
(`strict` stays strict); every refusal before the goggles are touched; no driver change, no admin rights.
USB reads only under `C:/dev/.goggles-lock`, read-only, at most the identity request of `Goggles.detect()`.

## Stages

| # | What | Ready when |
|---|---|---|
| 1 | Diagnosis, fix in `orchestrator/goggles_usb.py`, tests on a fake libusb0 backend, NEG vs `dd3dda9`, one read-only live proof | Cause with observed values below; tests pass; `NEG OK`; proof prints `zv902` |

## Status

- [ ] 1a Diagnosis (cause with observed values)
- [ ] 1b Fix + tests + NEG
- [ ] 1c Live read-only proof
- [ ] 1d FAQ fact paragraph

## Cost notes
