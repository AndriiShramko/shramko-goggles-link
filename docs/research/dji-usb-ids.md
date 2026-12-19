# DJI USB ids (vendor 2ca3): what each id is, and what it is not

Research note for [issue #33](https://github.com/AndriiShramko/shramko-goggles-link/issues/33).
Snapshot: upstream `main` @ `52c0b482` (2026-12-18); sources retrieved 2026-12-19. Research note:
read-only, no commands were run on anyone's goggles, no USB capture was made here, and this note
changes no code. Any future naming table in code is separate work (see *Not confirmed* and
*Sources*); the current naming authority is `orchestrator/device_profiles.py` at the baseline.

## What is 2ca3:1020 ("Vision")?

1. **"Vision" is a driver's interface name, not a product.** A libusb-win32-based DJI Windows
   driver package names one of the vendor bulk
   interfaces **"DJI Vision (Interface 3)"**, and its hardware-id list spans several products:
   `USB\VID_2CA3&PID_1020&MI_00`, `…&PID_1020&MI_01`, `…&PID_001F&MI_03`, `…&PID_0020&MI_03`,
   `…&PID_1010&MI_00/01`, `…&PID_3003&MI_03`, `…&PID_3180&MI_03`, `…&PID_001D&MI_02`, plus
   `2756:*` ids under DJI's legacy vendor id (list re-quoted 2026-12-19 from
   [Outbyte's driver page](https://outbyte.com/drivers/network/dji/vision-interface-3) and
   [Treexy's](https://treexy.com/products/driver-fusion/database/id/usb/vid_2ca3/pid_1020)).
   A Windows device called "Vision" therefore says *which driver interface* it is, not *which device*.
2. **`2ca3:1020` itself has at least three documented roles:**
   - **Mini 2 remote controller (RC231), PC-facing mode.** Enumerated on Windows as
     `USB\VID_2CA3&PID_1020&REV_0404&MI_01` "HS-Data Channel" and `…&MI_00` "MA Channel";
     DJI support said in 2020 it had no Windows driver planned
     ([MavicPilots thread 103622](https://mavicpilots.com/threads/mini-2-drivers-for-the-remote-controller-windows-10.103622/),
     ekoslav, 2020-12-24 — EV-R, as reported; the forum refused non-browser clients on 2026-12-19,
     so these names were not re-read then). A 2023 Linux kernel log from the same controller class shows
     `idVendor=2ca3, idProduct=1020, Product: C5`
     ([askubuntu, 2023-03-14](https://askubuntu.com/questions/1459287/dji-mini-2-controller), EV-R).
   - **The internal Sparrow2 "C5" SDR die inside Goggles 3 and N3.** On the goggles' **internal**
     USB bus: "The booted Sparrow2 die ("C5") enumerates on the goggles' internal xHCI bus (`2-1`)
     as `2ca3:1020` (5000 Mbps, USB composite class EF, 11 vendor-specific ff/43/01 interfaces)" —
     reported live by LAP87/OpenDJI ([MIT-licensed](https://github.com/LAP87/OpenDJI/blob/main/LICENSE))
     on a retail N3 fw 01.00.0900 and Goggles 3 fw 01.00.1400
     ([findings/sdr/sparrow2-architecture.md](https://github.com/LAP87/OpenDJI/blob/main/findings/sdr/sparrow2-architecture.md),
     @ `98747382`, 2026-12-19 — EV-T; their live observation, not reproduced here).
   - **Aircraft side of the link.** The DJI RC 2's internal host sees a Neo 2 as `2ca3:1020`,
     product string "C5", via its "MA Channel"
     ([whitelewi1-ctrl/dji-rc2-research README](https://github.com/whitelewi1-ctrl/dji-rc2-research/blob/master/README.md),
     @ `fc5949ac`, 2026-12-19 — EV-T).
3. **A fourth appearance is inside firmware, not on the port.** The merged N3 research pack found
   `2ca3:1020` declared in the 0900/1000 pipeline config, and states its own limit verbatim: the
   JSON's USB identifiers "are **not proof of an external PC input**: its declaration names
   `2ca3:1020`, interface 3, while the owner's observed PC-facing device is `2ca3:0020` and the
   approved identity exchange used interface 4"
   ([N3_STOCK_FOLLOWUP.md:142-146](https://github.com/AndriiShramko/shramko-goggles-link/blob/52c0b48274dfc5f0010b4bfc2347fa225ebf4137/docs/research/n3/N3_STOCK_FOLLOWUP.md#L142),
   EV-T/EV-R).
4. **Not confirmed:** whether **any goggles operating mode exposes `2ca3:1020` on the external,
   PC-facing port.** No registered source shows it; the only PC-facing goggles observation in the
   repo's own research is `2ca3:0020`. See *Not confirmed* item 1.
5. **Practical consequence for this program:** it opens only `2ca3:0020`
   ([duml.py:19-20](https://github.com/AndriiShramko/shramko-goggles-link/blob/52c0b48274dfc5f0010b4bfc2347fa225ebf4137/orchestrator/duml.py#L19))
   and names the model from the DUML identity reply, never from the id
   ([device_profiles.py](https://github.com/AndriiShramko/shramko-goggles-link/blob/52c0b48274dfc5f0010b4bfc2347fa225ebf4137/orchestrator/device_profiles.py));
   a `2ca3:1020` or "Vision" device is listed generically by `other_dji`/`usb_label`
   ([winpnp.py:405-422](https://github.com/AndriiShramko/shramko-goggles-link/blob/52c0b48274dfc5f0010b4bfc2347fa225ebf4137/orchestrator/winpnp.py#L405))
   and can never get service mode (AGENTS.md rule, quoted in the identity section below).

## Id register: ids with product/mode evidence

Columns: id | observed name(s) | product/mode | class | source | is the id named in
`orchestrator/goggles_usb.py` or `orchestrator/winpnp.py` (verified by grep at `52c0b482`).

| id | observed name(s) | product/mode | class | source | named in code? |
|---|---|---|---|---|---|
| 0008 | "Mavic Mini MR1SD25 Remote controller" (usb.ids); "DJI USB Virtual COM" (driver DB) | Mavic Mini remote controller | EV-D | [usb.ids vendor page](https://usb-ids.gowdy.us/read/UD/2ca3); [Treexy pid_0008](https://treexy.com/products/driver-fusion/database/id/usb/vid_2ca3/pid_0008) | no |
| 001f | "Vision / Bulk Interface (Interface 3 / MI_03)"; "DJI USB Virtual COM" (MI_04) | Mavic Pro RC and aircraft PC mode; DJI FPV Goggles V1/V2 bulk video path | EV-T | [Evols/dji-goggles-bridge README](https://github.com/Evols/dji-goggles-bridge/blob/main/README.md) @ `72c5f1d3`; [dji_protocol `usb_protocol.md`](https://github.com/samuelsadok/dji_protocol); [Treexy pid_001f](https://treexy.com/products/driver-fusion/database/id/usb/vid_2ca3/pid_001f) | no |
| 0020 | "Goggles3" bus name; "Remote NDIS…", "BULK Interface" (Windows logs) | PC-facing mode **shared** by Goggles 3, Integra, Goggles 2, N3 and the O4 Air Unit Pro; DJI DBUS main communication path | EV-C + EV-R + EV-T | [duml.py:19](https://github.com/AndriiShramko/shramko-goggles-link/blob/52c0b48274dfc5f0010b4bfc2347fa225ebf4137/orchestrator/duml.py#L19), [winpnp.py:24](https://github.com/AndriiShramko/shramko-goggles-link/blob/52c0b48274dfc5f0010b4bfc2347fa225ebf4137/orchestrator/winpnp.py#L24), issues [#6](https://github.com/AndriiShramko/shramko-goggles-link/issues/6)/[#131](https://github.com/AndriiShramko/shramko-goggles-link/issues/131) logs, [dji_protocol lsusb dumps](https://github.com/samuelsadok/dji_protocol/tree/master/lsusb) @ `50c71b65`, [rc2-research](https://github.com/whitelewi1-ctrl/dji-rc2-research) | **yes — both files** (`goggles_usb.py` via the `duml.VID`/`duml.PID` constants it imports, plus literal strings; `winpnp.VIDPID`) |
| 0025 | vendor DIAG composite (5 ff interfaces) | listed "DJI DBUS (another model)" in the RC 2 driver config; Osmo Action 6 vendor/DIAG mode before switching to 8004 | EV-T | [rc2-research README](https://github.com/whitelewi1-ctrl/dji-rc2-research/blob/master/README.md); [xvfex blog analysis](https://blog.xvfex.com.cn/analysis/kernel/debug/usb/dji-osmo-uvc-uac2-id-table) | no |
| 0031 | "DJI CineSSD" (kernel comment) | DJI CineSSD storage; Linux quirk `USB_QUIRK_NO_LPM` | EV-D | [quirks.c in torvalds/linux](https://raw.githubusercontent.com/torvalds/linux/master/drivers/usb/core/quirks.c) (`{ USB_DEVICE(0x2ca3, 0x0031) }`, retrieved 2026-12-19) | no |
| 0040 | (no product string; ff/ff/00 endpoints) | Sparrow2 die in BootROM (reset/flashing state) — OpenDJI reported; same id appears in a user's Linux log | EV-T + EV-R | [sparrow2-architecture.md](https://github.com/LAP87/OpenDJI/blob/main/findings/sdr/sparrow2-architecture.md); [askubuntu 1459287](https://askubuntu.com/questions/1459287/dji-mini-2-controller) | no |
| 1002 | "iAP Interface" (IF0, both dumps); IF1 string differs by product: "com.dji.logiclink" (N3) / "com.dji.common" (Mavic Pro RC) | MFI/mobile (iPhone accessory) mode: Goggles N3 and Mavic Pro RC (shared PID 1002 and class triplets; distinct IF1 strings) | EV-T | [lsusb_dji-goggles-n3_mfi.txt](https://raw.githubusercontent.com/samuelsadok/dji_protocol/master/lsusb/lsusb_dji-goggles-n3_mfi.txt) and [lsusb_dji-m1p-rc_mfi.txt](https://raw.githubusercontent.com/samuelsadok/dji_protocol/master/lsusb/lsusb_dji-m1p-rc_mfi.txt) @ `50c71b65` | no |
| 1020 | "Vision" (Windows INF name); "MA Channel"/"HS-Data Channel"; "C5" | **shared id, three roles** — see the section above: RC231 PC-facing mode; internal Sparrow2 C5 die; aircraft side seen by RC 2 | EV-R + EV-T | links in the section above | no |
| 1021 | "DJI Virtual Joystick" (Windows, upstream #131 log); config "mtp_bulk_adb" | reported as DJI RC 2 normal mode (IF0 vendor bulk DUML, IF1 MTP, IF2 ADB); the Windows name ↔ product mapping is **not established** | EV-T + EV-R | [rc2-research README](https://github.com/whitelewi1-ctrl/dji-rc2-research/blob/master/README.md); [#131 log](https://github.com/AndriiShramko/shramko-goggles-link/issues/131) | no |
| 4006 | "Quectel USB Composite Device"/"BAIWANG USB Composite Device"; Quectel DM/NMEA/AT/Modem ports | reported (not verified) as the DJI Cellular Dongle, a re-badged Quectel LTE module: Treexy shows only the listing and the interface names; the product and the module part number come from the 51cto post alone (see *Not confirmed* 8) | EV-R (listing) + EV-T (product, as reported) | [Treexy pid_4006](https://treexy.com/products/driver-fusion/database/id/usb/vid_2ca3/pid_4006) (re-quoted 2026-12-19); [51cto post](https://blog.51cto.com/u_16213612/14732771) (site serves a challenge to non-browser clients on 2026-12-19; EG25-G attribution kept as reported) | no |
| 8004 | product string "OsmoAction6", UVC+UAC2 composite (5 interfaces) | DJI Osmo Action 6 normal (webcam + audio) mode | EV-T | [xvfex blog lsusb analysis](https://blog.xvfex.com.cn/analysis/kernel/debug/usb/dji-osmo-uvc-uac2-id-table) | no |

Context — related ids seen in the same sources, **not** rows of the 2ca3 register:
`2756:*` (DJI's legacy vendor id, in the same "Vision" INF list), `2dc9:0001` (newer DJI vendor
id, per rc2-research), `18d1:4ee7` (Google's ADB id used during RC 2 boot) and `05c6:901d`
(Qualcomm DIAG on the RC 2) — EV-T.

## Id register: ids known only from driver listings (product unknown)

These ids appear in DJI Windows driver hardware-id lists (Treexy Driver Fusion database, pages
per id re-quoted 2026-12-19, plus [Outbyte's "Vision (Interface 3)"](https://outbyte.com/drivers/network/dji/vision-interface-3)).
**Product/mode is unknown for every row** — membership in a driver's list is not a product
identification. Evidence class: **EV-R** for the driver-listing rows; the three rows drawn from
the rc2-research **driver configuration** (0022, 1022, 1023) are **EV-T** (third-party research),
still product unknown. `named in code?` = no for all rows (verified by grep at the baseline).
Listing-name shorthand: "Virtual COM" abbreviates the driver's *USB Virtual COM* entry — most
rows carry both "device-innovations DEVICE USB Virtual COM" and "DJI USB Virtual COM"; the exact
per-row listing governs (see 2dc9, which carries only the device-innovations name, no MI suffix).
"Debug"/"Protocol" = *DJI USB VCOM For Debug/For Protocol*.

| id | observed listing (interface membership) |
|---|---|
| 0015 | Virtual COM MI_01 |
| 0016 | Virtual COM MI_02 |
| 0017 | Virtual COM MI_02 |
| 0018 | Virtual COM MI_02 |
| 0019 | Virtual COM MI_01 |
| 001a | Virtual COM MI_02 |
| 001b | Virtual COM MI_02 |
| 001c | Virtual COM MI_03 |
| 001d | Virtual COM MI_00; Vision MI_02 |
| 001e | Virtual COM MI_02 |
| 0022 | EV-T — DBUS driver config "new model" ([rc2-research](https://github.com/whitelewi1-ctrl/dji-rc2-research/blob/master/README.md) `dbus_pc.json` section) — product still unknown |
| 1003 | listed as "DJI C1" under Universal Serial Bus devices on [Treexy's vendor page](https://treexy.com/products/driver-fusion/database/id/usb/vid_2ca3/) — product unknown |
| 1004 | listed as "DJI C1", same page — product unknown |
| 1005 | Virtual COM MI_02 |
| 1006 | Virtual COM MI_02, MI_04 |
| 1010 | VCOM For Protocol MI_02; VCOM For Debug MI_04; Vision MI_00, MI_01 |
| 1022 | EV-T — DBUS config "another model" (rc2-research) — product unknown |
| 1023 | EV-T — DBUS config "another model" (rc2-research) — product unknown |
| 1030 | VCOM For Protocol MI_02; VCOM For Debug MI_04 |
| 2dc9 | "device-innovations DEVICE USB Virtual COM" (exact Treexy listing for `VID_2CA3&PID_2DC9`, **no MI suffix**; EV-R) — as *product* id `2ca3:2dc9`, numerically also DJI's newer *vendor* id `2dc9`; no inference made |
| 3003 | Virtual COM MI_04; Vision MI_03 |
| 3004 | Virtual COM MI_04 |
| 3180 | Virtual COM MI_04; Vision MI_03 |
| 4001 | Virtual COM MI_02 |
| 4002 | Virtual COM MI_02 |
| 4009 | Virtual COM MI_02 |
| 4010 | Quectel USB ports (DIAG MI_02, Modem MI_03 on [Treexy pid_4010](https://treexy.com/products/driver-fusion/database/id/usb/vid_2ca3/pid_4010)) — cellular-module pattern like 4006; product unknown |
| 4016 | Virtual COM MI_02 |

Note: `usb.ids` — the main Linux naming database — lists **only `2ca3:0008`** for DJI
([vendor page](https://usb-ids.gowdy.us/read/UD/2ca3), retrieved 2026-12-19); separately, the kernel has a
quirk entry (not a name) for `2ca3:0031` ([quirks.c](https://raw.githubusercontent.com/torvalds/linux/master/drivers/usb/core/quirks.c)).
Everything else above is named only by Windows driver data or vendor descriptor strings. That
sparseness is itself the answer to "why is my Linux box showing bare ids?".

## Operating modes and interface layouts

| Mode | id / descriptors | Interfaces (as documented) | Evidence |
|---|---|---|---|
| Goggles 3 stock PC mode | 2ca3:0020 | Windows log in #131: MI_00 RNDIS (usbrndis6), MI_02 mass storage (USBSTOR), MI_03/05/06/07 vendor bulk (libusb0_device), MI_04 "BULK Interface" (WINUSB); parent usbccgp | EV-R [#131](https://github.com/AndriiShramko/shramko-goggles-link/issues/131) |
| Goggles 3 service / ADB mode | 2ca3:0020 | Windows log in #6: MI_00 "USB Serial Device" (usbser), MI_02 "ADB Interface" (WINUSB); parent usbccgp | EV-R [#6](https://github.com/AndriiShramko/shramko-goggles-link/issues/6) |
| Integra / Goggles 2 Virtual Flight (bridge) | 2ca3:0020 | control interface MI_04, class ff/43/01 ([bridge_goggles2.py:1771-1793](https://github.com/AndriiShramko/shramko-goggles-link/blob/52c0b48274dfc5f0010b4bfc2347fa225ebf4137/orchestrator/bridge_goggles2.py#L1771)); Goggles 2 answers the identity request on a new open ([research/goggles2](https://github.com/AndriiShramko/shramko-goggles-link/tree/main/docs/research/goggles2)) | EV-C + EV-R |
| N3 stock PC mode | 2ca3:0020, bcdDevice 0x0504 | 8 interfaces: RNDIS (class e0), mass storage (08/06/50), five vendor bulk ff/43/01; **no ADB** ([n3_usb_cache.json](https://github.com/AndriiShramko/shramko-goggles-link/blob/52c0b48274dfc5f0010b4bfc2347fa225ebf4137/docs/research/n3/evidence/n3_usb_cache.json) descriptor; confirmed by [dji_protocol n3_pc dump](https://raw.githubusercontent.com/samuelsadok/dji_protocol/master/lsusb/lsusb_dji-goggles-n3_pc.txt), config string "rndis,mass_storage,bulk,acm") | EV-R/EV-T |
| tinkerglass USB mode (Goggles 3) | 2ca3:0020, bcdDevice 0x0540 | three interfaces, class ff, subclass 0x54; WinUSB with no driver step ([TINKERGLASS.md](../TINKERGLASS.md); [tinkerglass_guard.py:6-29](https://github.com/AndriiShramko/shramko-goggles-link/blob/52c0b48274dfc5f0010b4bfc2347fa225ebf4137/orchestrator/tinkerglass_guard.py#L6)) | EV-C |
| MFI / mobile mode | 2ca3:1002 | 2 interfaces, iConfiguration "MFI": IF0 iAP bulk pair (ff/f0/00, "iAP Interface"); IF1 ff/f0/01 — string is "com.dji.logiclink" on the N3 dump and "com.dji.common" on the Mavic Pro RC dump (same PID/classes, distinct IF1 names) | EV-T |
| RC231 (Mini 2 RC) PC mode | 2ca3:1020, REV_0404 | MI_00 "MA Channel", MI_01 "HS-Data Channel" | EV-R [MavicPilots 103622](https://mavicpilots.com/threads/mini-2-drivers-for-the-remote-controller-windows-10.103622/) |
| RC 2 normal mode | 2ca3:1021, config "mtp_bulk_adb" | IF0 vendor bulk (DUML, subclass 0x43), IF1 MTP, IF2 ADB (stays offline) | EV-T [rc2-research](https://github.com/whitelewi1-ctrl/dji-rc2-research/blob/master/README.md) |
| Internal C5 die (G3 / N3) | 2ca3:1020, SuperSpeed | composite class EF, 11× ff/43/01; 4/7/8/9 held by `dji_sdrs_agent`; **internal bus only, as reported** | EV-T [OpenDJI](https://github.com/LAP87/OpenDJI/blob/main/findings/sdr/sparrow2-architecture.md) |
| Sparrow2 BootROM | 2ca3:0040 | ff/ff/00, EP 0x01 OUT / 0x81 IN, 64-byte packets; re-appears until the die is loaded | EV-T [OpenDJI](https://github.com/LAP87/OpenDJI/blob/main/findings/sdr/sparrow2-architecture.md) |

A product×mode combination with no source row above is **not** implied (for example: no claim
that the Integra has an MFI mode; no claim that Goggles 3 boots to 0040 externally).

## Identity, interfaces, drivers, permissions, compatibility are different things

Five distinctions this project treats as safety-relevant:

1. **Device identity.** The VID:PID is shared: `2ca3:0020` appears on Goggles 3, Integra,
   Goggles 2, N3 and a camera unit ([winpnp.py:372-373](https://github.com/AndriiShramko/shramko-goggles-link/blob/52c0b48274dfc5f0010b4bfc2347fa225ebf4137/orchestrator/winpnp.py#L372):
   "DJI uses the same USB id (2CA3:0020) for several products (Goggles 3, Goggles 2, Integra,
   drones)"; dji_protocol dumps show 0020 on N3 *and* O4 Air Pro). The model comes only from the
   DUML identity reply (`E3T ZV902 …`, [device_profiles.py](https://github.com/AndriiShramko/shramko-goggles-link/blob/52c0b48274dfc5f0010b4bfc2347fa225ebf4137/orchestrator/device_profiles.py)).
2. **Interface availability.** Which MI numbers and classes exist depends on the mode and
   firmware (table above): the same 0020 shows ADB interfaces in service mode and none in stock
   mode; the N3 has no ADB interface at all.
3. **Driver binding.** Windows binds usbser/USBSTOR/RNDIS/WINUSB/libusb0 per interface
   (#131's log mixes libusb0_device and WINUSB on one device); Linux binds cdc-acm/usbfs by
   class; macOS needs no driver. "Vision" or "Virtual COM" names describe the binding, not the device.
4. **Access permission.** Linux needs the udev rule
   ([linux/70-dji-goggles.rules](https://github.com/AndriiShramko/shramko-goggles-link/blob/52c0b48274dfc5f0010b4bfc2347fa225ebf4137/linux/70-dji-goggles.rules));
   Windows needs the right driver installed; the mac-app's presence check matches
   [vendor only](https://github.com/AndriiShramko/shramko-goggles-link/blob/52c0b48274dfc5f0010b4bfc2347fa225ebf4137/mac-app/app/Sources/GogglesLink/SystemProbes.swift#L15)
   (context: a visible device ≠ an openable one).
5. **Application compatibility.** On the **standard service-mode path** the program *refuses* the
   N3 by design — `device_profiles.py` dispatches the N3 (`zv300`) to `refused`, sending nothing
   beyond identification
   ([device_profiles.py:39](https://github.com/AndriiShramko/shramko-goggles-link/blob/52c0b48274dfc5f0010b4bfc2347fa225ebf4137/orchestrator/device_profiles.py#L39);
   [STATUS.md](../STATUS.md)). Separately, since **1.7.2** the window offers a **released, opt-in
   experimental N3 picture** card that starts only after you accept its warning; community testers
   got a picture on some N3 firmware, and the maintainer has no N3 and did not check it themselves
   ([README](../../README.md); [1.7.2 notes](../releases/1.7.2.md)). The protected-path refusal and
   the opt-in beta are different things: a device can be perfectly visible and still unsupported
   on the standard path.

So: **visible in the OS ≠ the program can talk to it ≠ the program supports it.** The rule in
the repo's AGENTS.md reads (its bold markup dropped):

> Two DJI devices can share one VID:PID (`2ca3:0020`), for example Goggles 3 and an Integra.
> Select every USB open by bus name or port; never scan or send to "the first DJI device".
> Service mode only for a device already identified as Goggles 3 (`zv902`); any other identity
> is refused.

## How Windows, macOS and Linux name these devices

- **Windows:** the friendly name comes from whichever driver bound the interface — DJI's own
  ("Vision", "USB Virtual COM", "VCOM For Debug/Protocol", "DJI Virtual Joystick") or a class
  name ("Remote NDIS based Internet Sharing Device", "USB Serial Device", "ADB Interface"). The
  bus name carries the device serial; the program strips it for display
  ([winpnp.py `usb_label`](https://github.com/AndriiShramko/shramko-goggles-link/blob/52c0b48274dfc5f0010b4bfc2347fa225ebf4137/orchestrator/winpnp.py#L405)).
- **macOS:** no DJI driver; IORegistry/libusb show the descriptor strings ("C5", "iAP
  Interface", "com.dji.logiclink" on the N3 / "com.dji.common" on the Mavic Pro RC); the mac-app
  checks vendor presence only (file:line above).
- **Linux:** `lsusb` names a device only if usb.ids knows it — today **only 0008** — otherwise
  raw `2ca3:xxxx` plus descriptor strings; separately, the kernel has a quirk entry (`USB_QUIRK_NO_LPM`)
  for 0031 (CineSSD), which changes power management, not the name `lsusb` shows.
- Consequence: one device can be "Vision" on Windows, an unnamed `2ca3:1020` on Linux, and a
  string-only device on macOS. **Names are OS artefacts; ids are device artefacts; neither alone
  is a model identity.**

## Read-only: how to list DJI devices yourself

These commands only read the host's USB state — nothing is opened on the device side beyond the
host enumerating it, and nothing is sent to goggles.

- **Windows** (the two [FAQ](../FAQ.md) commands, run by the repo on Windows 10 22H2 only):
  `Get-PnpDevice | Where-Object InstanceId -like 'USB\VID_2CA3*' | Format-Table Status, Class, FriendlyName, InstanceId -AutoSize`
  and the companion
  `Get-PnpDevice | Where-Object InstanceId -like 'USB\VID_2CA3*' | Get-PnpDeviceProperty -KeyName DEVPKEY_Device_Service, DEVPKEY_Device_DriverInfPath | Format-Table InstanceId, KeyName, Data -AutoSize`.
- **macOS:** `system_profiler SPUSBDataType` (read-only listing).
- **Linux:** `lsusb -d 2ca3:` — what the program's own read-only N3 report does
  ([n3_linux_report.py](https://github.com/AndriiShramko/shramko-goggles-link/blob/52c0b48274dfc5f0010b4bfc2347fa225ebf4137/orchestrator/n3_linux_report.py#L30)).

When you report a device: record **id, MI number, driver/service name, bus name with the serial
number removed**, the OS, and the mode/goggles menu state you saw it in. Do not post serials,
paths or account names. This note gives no instructions to change drivers, send commands to
goggles, or switch modes; driver-swap guides exist elsewhere in this repo's docs for the bridge
path and are not part of this research.

## Not confirmed

1. **External PC-facing exposure of `2ca3:1020` on any goggles mode.** No registered source shows
   it; the N3 pack explicitly refuses the inference (quoted above). Resolving evidence: one
   read-only USB enumeration log from an owner in the mode in question (gated hardware work, not
   part of this note).
2. **What product the name "DJI Virtual Joystick" (2ca3:1021 in #131's log) maps to.** rc2-research
   reports 1021 as RC 2 normal mode; #131's log shows the name on a Goggles 3 PC where DJI
   Assistant 2 was *not* running, and whether an RC 2 was attached at all is not stated — the
   name↔product link is unresolved. Resolving evidence:
   before/after enumeration logs with and without an RC 2 attached.
3. **Product identity of the driver-list-only ids** (all rows of the second register, including
   "DJI C1" 1003/1004, the `2ca3:2dc9` entry and the cellular-pattern 4010). Resolving evidence:
   any log pairing one id with a product name on a known device.
4. **Whether MFI mode (1002) occurs on goggles other than the N3.** dji_protocol shows N3 and
   Mavic Pro RC only. Resolving evidence: a Goggles 3/Integra dump in that mode.
5. **Whether the "C5" die is the same silicon across RC231, Neo 2 and the goggles.** Sources
   report the same product string and interface pattern; nobody published a die-level comparison.
   Resolving evidence: a published die-level or chip-marking comparison, or a vendor document,
   covering at least two of these products.
6. **usb.ids coverage** beyond 0008 as of 2026-12-19 (0031 is a kernel quirk entry, not a usb.ids
   name) — the database evolves; rows carry retrieval dates. Resolving evidence: the usb.ids vendor
   page re-read on a later date.
7. **The physical topology behind the N3 firmware-config 1020 declaration** — unresolved in the
   merged pack ("their physical topology and any alternate routes remain unresolved").
   Resolving evidence: N3 research that shows the physical route of that declaration (gated
   hardware work, not part of this note).
8. **The product and module behind 4006.** Treexy shows a DJI-vendor-id composite with
   Quectel/BAIWANG names; the "DJI Cellular Dongle" product and the module part number rest on the
   51cto post alone, which served a challenge page to non-browser clients on 2026-12-19. Resolving
   evidence: a readable public source, such as an enumeration log from a known DJI Cellular Dongle
   or a DJI or module-vendor document, that pairs 4006 with the product.

## How to add an id or a report (maintenance)

- Add a row with: the id, every **observed name with its source**, product/mode **only if a
  source names it** (else `unknown`), the evidence class, a resolvable link and retrieval date,
  and the `named in code?` column — re-verified by grepping `orchestrator/goggles_usb.py` and
  `orchestrator/winpnp.py` at the then-current commit (today only 0020 is named; a future code
  change may extend that — update the column then, not before).
- Re-check the slow-moving sources when revisiting: usb.ids vendor page, kernel `quirks.c`, the
  driver-DB hardware lists, and the third-party repos' findings (the revision each was read at is
  named in *Sources*, so a re-check has a diff to start from; the links themselves open the
  current branch).
- User reports: redact serials/paths first, keep contradictions as separate dated rows, and
  claim a task in its issue per [CONTRIBUTING](../../CONTRIBUTING.md) before writing.
- **This note is documentation-only.** A code naming table keyed on ids would be a separate
  issue and PR (with tests); nothing in this file proposes one as part of this contribution.

## Sources

Evidence classes used in this note: EV-D = vendor-documented (DJI, usb.ids, kernel source);
EV-R = reported by a community member or listed by a public driver database, with a link, not
reproduced by us; EV-T = reported by third-party research (repositories, blogs); EV-C = what this
repository's code or docs contain at the baseline.

Retrieved 2026-12-19 (third-party research is cited as
*reported*, never as our verification).

1. [usb.ids vendor page for 2ca3](https://usb-ids.gowdy.us/read/UD/2ca3) — EV-D.
2. [Linux kernel `drivers/usb/core/quirks.c`](https://raw.githubusercontent.com/torvalds/linux/master/drivers/usb/core/quirks.c) — EV-D.
3. Driver databases: [Treexy VID 2ca3 index](https://treexy.com/products/driver-fusion/database/id/usb/vid_2ca3/) and
   per-PID pages (`pid_0008` … `pid_4016`); [Outbyte "DJI Vision (Interface 3)"](https://outbyte.com/drivers/network/dji/vision-interface-3) — EV-R (factual listings).
4. [MavicPilots thread 103622](https://mavicpilots.com/threads/mini-2-drivers-for-the-remote-controller-windows-10.103622/) (2020-12-24) — EV-R.
5. [askubuntu question 1459287](https://askubuntu.com/questions/1459287/dji-mini-2-controller) (2023-03-14) — EV-R.
6. [LAP87/OpenDJI](https://github.com/LAP87/OpenDJI) @ `98747382` (MIT licence):
   [sparrow2-architecture.md](https://github.com/LAP87/OpenDJI/blob/main/findings/sdr/sparrow2-architecture.md),
   [g3-root-and-comparison.md](https://github.com/LAP87/OpenDJI/blob/main/findings/root-and-security/g3-root-and-comparison.md) — EV-T.
7. [whitelewi1-ctrl/dji-rc2-research](https://github.com/whitelewi1-ctrl/dji-rc2-research) @ `fc5949ac` (branch `master`):
   [README.md](https://github.com/whitelewi1-ctrl/dji-rc2-research/blob/master/README.md) — EV-T.
8. [samuelsadok/dji_protocol](https://github.com/samuelsadok/dji_protocol) @ `50c71b65` (branch `master`;
   **no licence file declared** — facts cited, no code copied):
   [lsusb dumps](https://github.com/samuelsadok/dji_protocol/tree/master/lsusb) — EV-T.
9. [Evols/dji-goggles-bridge](https://github.com/Evols/dji-goggles-bridge) @ `72c5f1d3`:
   [README.md](https://github.com/Evols/dji-goggles-bridge/blob/main/README.md) — EV-T.
10. [xvfex blog: DJI Osmo UVC/UAC2 id-table analysis](https://blog.xvfex.com.cn/analysis/kernel/debug/usb/dji-osmo-uvc-uac2-id-table) — EV-T.
11. [51cto post on the DJI cellular dongle](https://blog.51cto.com/u_16213612/14732771) (challenge page served
    to non-browsers on the retrieval day; content kept as reported) — EV-T.
12. Upstream at `52c0b482`: [issues #6](https://github.com/AndriiShramko/shramko-goggles-link/issues/6),
    [#131](https://github.com/AndriiShramko/shramko-goggles-link/issues/131),
    [N3_STOCK_FOLLOWUP.md](https://github.com/AndriiShramko/shramko-goggles-link/blob/52c0b48274dfc5f0010b4bfc2347fa225ebf4137/docs/research/n3/N3_STOCK_FOLLOWUP.md#L142),
    [n3_usb_cache.json](https://github.com/AndriiShramko/shramko-goggles-link/blob/52c0b48274dfc5f0010b4bfc2347fa225ebf4137/docs/research/n3/evidence/n3_usb_cache.json),
    `orchestrator/` code lines linked above (incl. [device_profiles.py](https://github.com/AndriiShramko/shramko-goggles-link/blob/52c0b48274dfc5f0010b4bfc2347fa225ebf4137/orchestrator/device_profiles.py)),
    [README](../../README.md), [releases/1.7.2.md](../releases/1.7.2.md) (opt-in experimental N3 picture),
    [FAQ.md](../FAQ.md), [STATUS.md](../STATUS.md),
    [TINKERGLASS.md](../TINKERGLASS.md), [AGENTS.md rules](../../AGENTS.md) — EV-C / EV-R.
