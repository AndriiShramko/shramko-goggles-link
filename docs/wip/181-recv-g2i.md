# Lane 181-recv-g2i: Goggles 2 / Integra in the tab "Goggles → PC"

Branch `lane/181-recv-g2i`, made from `origin/lane/181-recv` (b82aaa81). Brief (the GL development lead, 18.12.2026):
the picture of Goggles 2 and Integra on the PC, Windows and Mac. Andrey: "сделай то, что есть, то, что работает, и
занеси в план сделать остальное, чтобы весь экран показывало". Only verified working code, nothing invented.

## What the facts allow (recon 18.12.2026)
- Goggles 2 and Integra give their live picture only to a device in the phone's place: the goggles are the USB host,
  the phone is an AOA accessory (DUML / LogicLink framing). In PC mode G2 shows `2ca3:0020` with RNDIS, CDC data, mass
  storage and a vendor interface, but no video port (dr00min/o3-usb-decoder README, MIT; YStreamer issue #30, maintainer:
  G2 and Integra output only in host mode, "which is why the Pi is needed"). So the G3 path (OTG LiveView, UDP 9003 on
  192.168.60.2, `gui/recv/source.UdpLiveSource`) does not apply, and a PC cannot take the phone's place without being a
  USB device (excluded by the brief).
- A bridge can take the phone's place: a Raspberry Pi 4 with YStreamer (GPL-3.0). YStreamer's own docs list G2,
  Integra, G3 and N3; its defaults are RTSP on `rtsp://<pi>:554/stream` (H.264 passed through, not re-encoded) and an SRT
  listener on port 9000 (MPEG-TS, off by default), mDNS name `ystreamer.local`. Field confirmations found in its issues
  are N3 + Avata 2 and G3; no named G2 / Integra confirmation in the files read. No latency figures published.
- Only the drone's picture with the OSD the goggles add comes this way, not the goggles' menus (the whole screen).
  The full report with sources, licences and hardware prices is in the vault:
  `01 - Projects/Shramko Goggles Link/lead-reports/review-39/g2-integra-to-pc.md`.

## What this lane adds
- `gui/recv/g2i.py` (new): `BridgeSource`, a `gui/recv/source.Source` for `ReceiveSession`. ffmpeg pulls the bridge's
  stream as a **client** (RTSP over TCP, or SRT in caller mode) and stream-copies the H.264 to Annex-B on a pipe
  (`-c:v copy -bsf:v h264_mp4toannexb,dump_extra=freq=keyframe`): no re-encode, SPS/PPS before every keyframe.
  `AccessUnits` cuts that byte stream into access units byte for byte (a unit ends at the next SEI/SPS/PPS/AUD or the
  next picture's first slice, or after 8 ms of silence; the end of a stream flushes the last one). When ffmpeg ends
  (bridge gone), the source starts it again every 2 s; `ReceiveSession` restarts it after a 3 s stall while live.
- Security (`.claude/rules/public-surface-security.md` p.2): no listening port on the PC. The address is checked before
  ffmpeg starts: private, link-local, CGNAT/Tailscale (100.64/10) or loopback IPv4, `localhost`, or a single-label
  `.local` name; port 1-65535; RTSP path `^/[A-Za-z0-9._~/-]{0,120}$`. The URL is built from the checked parts, ffmpeg
  gets `-protocol_whitelist rtsp,rtp,udp,tcp` (RTSP) or `srt` (SRT), `-nostdin`, no shell. Nothing is written to the
  goggles or the bridge; the goggles are never opened by this code.
- `gui/recv/api.py` (one connection place): `start({'source':'bridge','bridge':{kind,host,port,path}})` makes a
  `BridgeSource` (a bad address is refused with `shell.rx_msg_bridge_bad` before anything starts, no ffmpeg with
  `shell.rx_msg_no_ffmpeg`); `state()` passes through `g2i.adjust_state` (the cable's "waiting for the picture" becomes
  `shell.rx_msg_bridge_waiting` with ffmpeg's first error line; `net` is `ready`, the USB setup button stays hidden).
  `start({'record':...})` without `source` is the cable exactly as before.
- `gui/ui/shell.html`: a "Goggles" picker above the panel (Goggles 3 · USB cable, the default / Goggles 2 / Integra ·
  bridge on the network), the bridge fields (stream RTSP/SRT, address, port, RTSP path), the bridge's 5 steps in the help,
  its idle text; the fields are locked while receiving. 13 new keys in all 14 languages (`shell.rx_source*`,
  `shell.rx_bridge_*`, `shell.rx_msg_bridge_*`), en synced into shell.html.
- `gui/jsapi.py`: the ReceiveApi docstrings name the new option and messages.

## Checked
- `tests/test_recv_g2i.py` (71): address accept/refuse lists, URL building, ffmpeg command and whitelist, AccessUnits
  byte for byte at 6 chunk sizes and mid-stream settles, the last picture at the end of a stream, restart after the
  bridge goes (fake ffmpeg), the window API refusals and the waiting state, the cable start unchanged, the messages in
  14 languages, and **an end-to-end run against a real ffmpeg SRT sender** (needs `SHRAMKO_FFMPEG` with libsrt and
  libx264; FFmpeg 9.1: ≥60 units in 5 s at 30 fps, one picture per unit, SPS on every IDR, 640x360).
- `tests/test_gui_181_recv_g2i_tab.py` (6) + `tests/r181_g2i_fake_api.js`: the real shell.html in headless Edge with a
  fake API: the cable is the default and sends `{"record":false}` exactly as before; the bridge shows its fields, steps,
  idle text and no USB setup; SRT hides the path and shows port 9000; Start sends the bridge as typed; running locks it.
- Manual e2e (FFmpeg 9.1, SRT sender 1280x720 at 60 fps, libx264 zerolatency): 313 units = 313 pictures in 5.2 s,
  SPS on all 6 IDRs, dropped 0, first unit 0.82 s; sender killed → ffmpeg's error line and retries; sender back → 780
  units in 13 s, first unit after 1.0 s; the saved Annex-B decodes (rc 0).
- Negative control (each mutation breaks one guarded behaviour; its test fails on the mutant, passes when restored),
  15 of 15 NEG OK: local address check off; public IPv4 let through; protocol whitelist dropped; SRT as listener; path
  check off; no flush at the end of a stream; settle holds back a taken NAL; no first-slice rule; no restart after the
  bridge goes; api ignores the bridge; state keeps the cable message; window always sends the bridge; USB setup row shown
  with the bridge; fields not locked while running; one language missing a key.
- Existing suites still pass: test_gui_181_recv_tab, test_gui_181_recv_steps, test_recv_api, test_recv_session, test_gui_i18n,
  test_i18n_all_keys (205 passed together with the two new files).

## Not checked (needs hardware we do not have)
- RTSP end to end: no RTSP server here (ffmpeg cannot serve RTSP); only the command and its failure against a closed
  port (~5.5 s on Windows, "Error number -138").
- YStreamer itself, a Pi 4, real Goggles 2 / Integra paired with a drone. Until then the tab says "bridge" and steps,
  never "works". What to buy is in the lead's inbox (vault).
- Latency of the bridge path: not measured, not claimed.

## Mac
`mac-app/backend/gl_receive.py` runs `UdpLiveSource` only. Plan: a `--bridge KIND HOST PORT PATH` option that builds the
source with `g2i.make_source` (same checks), the `status()` message mapping for `bridge_waiting` / `bridge_bad`, and the
picker in `ReceiveTab.swift`. Not in this lane: the Swift app cannot be built or tested on this Windows PC.

## Plan: the whole screen of Goggles 2 / Integra
The goggles' menus and HUD exist only inside the goggles. Showing them needs code on the goggles (root) that reads the
framebuffer or the screen composer and sends it out. On 18.12.2026: no public root for Goggles 2 or Integra; HaloOS
(community, not open source as far as found) runs on G2 0.9 through WebUSB and has an Integra test build "without root
yet"; the G2 FTP refuses default logins. Nobody has public code for the whole screen. When a root with open code
appears for G2 / Integra on a named firmware, a whole-screen sender becomes possible; until then this stays the plan.

## Integra USB check (descriptors only, no writes)
Read on 18.12.2026 15:17-15:18 under the goggles lock (`C:/dev/.goggles-lock`), Integra on this PC, no drone. Only the
Windows device list and the descriptors libusb cached at enumeration: no device opened, no string requests, nothing sent.
Picked by bus name (`e3t-...`; Goggles 3 on the same bus was `Goggles3-...`, same VID:PID).
- `2ca3:0020`, bcdDevice `0409`, high speed, one configuration:
  0 RNDIS `E0/01/03` (usbrndis6, adapter up), 1 CDC Data `0A`, 2 Mass Storage `08/06/50`, 3-7 vendor `FF/43/01` bulk.
  No ADB, no CDC ACM serial. Same set as our Goggles 2 snapshot in PC mode.
- The RNDIS link has only a Windows link-local `169.254.x` address: without a drone the goggles hand out no address,
  no `192.168.60.x`.
- So a cable network exists, but nobody has confirmed video over it, and it cannot be checked without a drone.
  Cheap next check with a drone paired to Integra: does `192.168.60.x` appear, does UDP 9003 arrive at the G3 receiver.
  If yes, Integra needs no bridge; if not, the bridge stays the path.
