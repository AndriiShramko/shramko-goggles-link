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

## Cause (observed 03.12.2026, read-only, under the lock)

Evidence: `usb-diag/diag1_enum.{py,txt}`, `usb-diag/diag2_ident.{py,txt}`. PnP: `pick_device` -> bus name
`Goggles3-<serial>`, verdict `zv902`, one DJI device (so `strict` = False). `libusb0_device.dll` loads, layout
`dji`, 5 nodes `\\.\libusb0-0006..0010--0x2ca3-0x0020`, one per bulk interface 3..7, class ff/43/01, endpoints
3:0x03/0x84, 4:0x04/0x85 (= wanted), 5:0x05/0x86, 6:0x06/0x87, 7:0x07/0x88. The device descriptor of each node
(also when read from the device by GET_DESCRIPTOR) has iProduct = 11..15 = the interface string
`BULK Interface`; `_product_of` therefore returns `BULK Interface` != bus name, and since the string is non-empty
`_libusb0_links` skipped every node -> `no goggles interface found (5 device node(s))`. The string table of the
device is still reachable through every node: 1 `DJI`, 2 `Goggles3-<serial>` (the real product = PnP bus name),
3 `<serial>`, 4 `rndis,mass_storage,bulk,acm`, 5/6 RNDIS strings. The DJI `location` field is
`0000.0014.0000.001.000...` on all five nodes (not a PnP instance id). The DLL reaches the node: no admin needed.

## Fix

`_node_bus_name` (goggles_usb.py): a node matches when the device behind it reports the chosen PnP bus name in
full as one of its string descriptors 1..15 (iProduct first). Exact, case-insensitive; never the serial, never
"the only node". `strict` unchanged in meaning: a node that does not report the bus name gets no link. One DJI
device: a node with no readable string at all is still accepted as before (pre-existing rule, not widened); a
node that reports strings but not the bus name is now skipped (also when iProduct = 0).
Proof for invariant 3 (second device arriving between PnP and enumeration): its nodes report its own product
(`e3t-<serial>` for Integra, shared serial does not matter) and are skipped; tests
`test_node_of_another_device_gives_no_link`, `test_late_second_device_nodes_are_skipped`.

## Status

- [x] 1a Diagnosis (cause with observed values)
- [x] 1b Fix + tests (`tests/test_libusb0_device.py`, 6 tests; with `test_device_profiles.py` 22 passed) +
  NEG OK vs `dd3dda9` (3 of 6 fail on old code), ruff clean
- [ ] 1c Live read-only proof
- [ ] 1d FAQ fact paragraph

## Cost notes
