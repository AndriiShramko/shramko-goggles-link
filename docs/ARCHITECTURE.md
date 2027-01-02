# Architecture

One launcher, two paths. The goggles model decides which path is used.

```
                 ┌─────────────────────────────┐
   USB  ───────► │  Shramko Goggles Link (PC)  │
   goggles       │  1. detect the model        │
                 │  2. choose the path         │
                 └───────────┬─────────────────┘
          Integra / Goggles 2│            │ Goggles 3
                             ▼            ▼
                 PATH A (DJI's own)   PATH B (Eyepiece)
```

Path A is called "the bridge" in the code (`orchestrator/bridge_goggles2.py`). The community launchers for Mac (`mac/`) and Linux (`linux/`) use path B only.

## Detecting the model

A DUML/V1 identity request to `28/1` over the goggles' vendor USB interface. The reply contains a string:
`E3T ZV900` → Goggles 2, `E3T ZV901` → Integra, `E3T ZV902` → Goggles 3.
(Interface MI04, class/subclass/protocol `ff/43/01`, bulk OUT `0x04`, IN `0x85`, VID:PID `2ca3:0020`.)

## Path A: Integra / Goggles 2 (DJI's own mode, no root)

The goggles are put into **DJI Virtual Flight** mode and take video over DJI's vendor USB protocol. The firmware stays the factory one.

- Based on **goggles-bridge** (GPL-3.0). Screen capture (Windows: `gfxcapture`/NVENC or `ddagrab`/AMF) → H.264 → V1 packets `0b/53` over USB.
- Handshake: heartbeat `00/00` → identity `00/ff` → simulator mode `0b/1a`.
- Driver: `libusb0_device.dll` (DJI USB driver 5.0.0.7, from a recent DJI Assistant 2 Consumer). A PC that still has the older driver (2023, `libusb0_dji.dll`) needs a newer DJI Assistant 2 for path A.
- The launcher's part: a wrapper around goggles-bridge that hides the console, shows the status and brings the dependencies.

## Path B: Goggles 3 (ours, the root step is done for the user)

Goggles 3 do not take video from a PC by themselves (checked: there is no Virtual Flight item in the menu and the simulator command is rejected). What works is a receiver in the goggles, **Eyepiece**, on top of temporary root. No public PC sender for it (**eyepiece-pc**) existed: **this is our main code**.

What the launcher does by itself, without the user:

1. **Turn on ADB** (temporary root). A DUML packet to WMS, `target 0x1b, cmd_set 0x07, cmd_id 0x64, payload 01`, over USB. It worked when the goggles drop off USB and come back with an ADB interface (`acm,adb`). Only cmd_id 0x64 is sent; if it does not switch the goggles, the program stops (a scan of other ids exists for developers only, off by default). Reference packet (seq 0x2711): `550e04662a1b112740076401349d`. The logic is from toolya (core/lib.rs, contract.rs).
2. **Start adb** (Google platform-tools) and wait for the device `e3t_zv902`.
3. **Install and start the natartos mods**: `overlay` (a transparent layer over the video) and `eyepiece` (the receiver). Files go only to `/vendor/natartos/` and `/data`, **never to `/system`** (writing to `/system` bricks the goggles beyond repair). Built from source (aarch64 cross-build) or taken from a release with a SHA-256 check.
4. **Forward the port**: `adb forward tcp:42420 tcp:42420`.
5. **Start eyepiece-pc** (our sender) → the picture is there.

Root lasts until the goggles are switched off. The files in `/vendor` stay until `--uninstall`. After a reboot of the goggles the launcher does step 1 again by itself.

### The Eyepiece protocol (our sender ↔ the goggles)

One TCP connection to `127.0.0.1:42420`, forwarded over USB by adb. All headers are little-endian, 8 bytes: `'E' 'P' type flags u32 len` + payload. Version 1.

| Direction | type | Payload |
|---|---|---|
| PC → goggles | `0x04` STREAM | width, height, codec, fps: **before** the video (the decoder needs the size) |
| PC → goggles | `0x01` VIDEO | `pts_us`, codec + Annex-B access unit; `flags` bit0 = keyframe |
| PC → goggles | `0x02` PING | `t_pc_us` |
| PC → goggles | `0x03` CTRL | op: 1 recenter, 2 quit |
| goggles → PC | `0x81` POSE | yaw/pitch/roll in degrees + time (head tracking, 100 Hz) |
| goggles → PC | `0x82` PONG, `0x84` FRAME (statistics), `0x85` INFO | service messages |

Head tracking goes to opentrack (UDP 4242), so you can look around in a simulator.

### Encoder requirements (lessons from suhocki's Mac sender and from Eyepiece)

H.264, exactly **1080p** (the panel has no scaler), **100 frames per second** on an even clock, **one reference picture per frame** (otherwise the goggles' decoder waits and falls behind), Annex-B, a keyframe every second. Our NVENC stream has one slice per frame; several are fine too (x264 with 17 slices came back from the goggles complete, 2026-11-29). With NVENC this is set by a low-latency `-tune` with `-rc cbr`, `-zerolatency 1`, `-bf 0` and `-refs 1`. What that NVENC stream, the one the goggles decode every day, carries (measured 12.12.2026 on an RTX 4090, driver 616.92, the bundled FFmpeg 9.1 and Shutter Encoder's build, `p1 ull`, 300 pictures of a test source, read with the sender's own `trace_headers` path): every PPS and slice has 1 active reference (`num_ref_idx_l0_default_active_minus1` 0, no slice override), the SPS says `max_num_ref_frames` 2, `frame_num` is 8 bits (`log2_max_frame_num_minus4` 4; it counts 0–99 between keyframes), and each picture is one slice. A card whose NVENC refuses `-refs 1` (#300, a GTX 1650) gets `-refs 0 -dpb_size 1` instead, kept only when its test stream has 1 active reference in every PPS and slice and `max_num_ref_frames` at most 2 (on an RTX 2060 SUPER that stream has `max_num_ref_frames` 1; `-refs 0` alone gives 3 and 3 active references there and on an RTX 4090).

## Parts of the repository

- `orchestrator/`: model detection, turning on ADB, installing and starting the mods, the port forward, choosing the path. One entry point, one window.
- `eyepiece-pc/`: the Windows sender (path B): capture + NVENC + the Eyepiece protocol + receiving the head pose. The encoder front end is adapted from goggles-bridge, the transport is our own.
- `scripts/`: fetch_upstreams and the build scripts.
- Path A uses goggles-bridge as a dependency (not a fork).

## Safety

- We never write to the goggles' `/system`.
- Binaries made by others run on the goggles only if they were built from source we have read, or checked by SHA-256 against a release.
- Root is temporary and local. `--uninstall` removes the files. The risk under DJI's terms (warranty, account) is the owner's.
