# Goggles to device: the PC receiver, designed (Track A, R1)

Status: design notes, partly overtaken by code; nothing run on goggles yet. The R1
recorder is written: [tools/goggles-recv](../../tools/goggles-recv/README.md) (#251).
It takes the OTG path recommended in section 2, and goggle-3-liveview's source shows
that path is simpler than it is drawn here: plain UDP from `192.168.60.2:9003` with an
8-byte header, one request packet and one acknowledgement per video unit. There is no
LogicLink tunnel and no DUML registration on it. So sections 1, 3 and 4 describe the
**other** path, the phone role of third-eye: use them for that path, and use section 4
from `[video]` down for what R1 still lacks (preview, MKV/MP4, OBS).

This complements [PLAN.md](PLAN.md). It is written from a close read
of the public protocol reverse-engineering — above all third-eye's
[PROTOCOL.md](https://github.com/wllm-rbnt/third-eye/blob/main/PROTOCOL.md)
(MIT, checked byte-for-byte against USB captures of a real Android phone and an
iPhone) — plus the READMEs of gogglecast and goggle-3-liveview.

## 1. The stream on the phone-role path, precisely

These facts are **measured** by third-eye against real captures, not inferred. They
hold for the phone role; whether the OTG path sends the same resolution, bitrate and
keyframe rhythm is for the first run on goggles to show:

- Video and control share one length-prefixed multiplexer, the "LogicLink"
  tunnel: magic `55 CC`, then channel (1 byte), version `0x57` (1 byte), payload
  length (u32 little-endian), payload. Channel `0x4A` carries video; channel
  `0x49` carries DUML control frames.
- Concatenating every `0x4A` payload in arrival order gives a byte-exact H.264
  Annex-B elementary stream. No container, no timestamps, no per-frame header.
  Only NAL types 1, 5, 7, 8 and 9 occur.
- The stream is 1920x1080, 30 fps, H.264 High profile level 5.2, CABAC,
  `max_num_ref_frames = 1`, `pic_order_cnt_type = 2`. Measured bitrate
  6.0-7.1 Mbit/s; median picture 22.6-26.2 kB; IDR 53-184 kB.
- The goggles sends SPS+PPS and an IDR once a second (median period about
  1000 ms). A client that attaches at a random moment waits at most about one
  second and then decodes everything after it. There is exactly one SPS and one
  PPS for the whole session; nothing is renegotiated mid-stream.
- The traffic is bursty: an IDR arrives as up to 45 back-to-back video packets
  once a second, then the link is idle for the rest of the 33 ms frame period.
  A reader has to keep up with that burst, not just the average rate.
- No video flows until the client registers: two `0x00/0x88` requests from
  `mobile_app.0` to `fpga_air.1`. After that the app answers the goggles' DUML
  requests (identity `0x00/0x81`, heartbeat `0x00/0x88`) within a few ms.

## 2. The USB role, and the recommended path

One fact decides the implementation: who is the USB host.

- In phone mode (AOA 2.0 / iOS iAP2) the **goggles is the host** and the phone
  is the device. third-eye therefore runs on a board with a USB Device
  Controller (Raspberry Pi 4B, `dwc2`). An ordinary Windows PC is a host too, so
  it **cannot** simply be plugged in on this path.
- The goggles' **"OTG Wired Connection" + "LiveView sharing"** setting makes the
  goggles a USB **device** that streams its liveview. goggle-3-liveview ships
  Windows, macOS and Linux viewers on exactly this path (the goggles enumerates
  as a RNDIS network adapter). The computer stays the host — the role it already
  has for this project's PC-to-goggles feature.
- gogglecast (GogglesView) proves a plain computer gets the feed over USB-C with
  no dongle: H.264 passthrough decoded live, up to 59/60 fps, the raw stream
  recorded with no re-encode, and UDP MPEG-TS / RTMP / SRT / HLS output for OBS.

**Recommendation.** Build the receiver on the OTG / LiveView-sharing device
path: the computer stays the USB host, the goggles is the device, and no gadget
emulation or extra board is needed. This is what `tools/goggles-recv` does; the
transport it uses is UDP (see the status note above), taken from goggle-3-liveview's
source.

## 3. What this repo already has

The receiver is mostly assembling pieces that already exist here:

| Piece | Where | State |
|---|---|---|
| DUML framing, CRC-8 (0x8C/0x77) and CRC-16 (0x8408/0x3692) | `orchestrator/duml.py` | done — the same framing the `0x49` control channel uses; the identity/heartbeat/registration replies are a small addition |
| H.264 Annex-B access-unit splitting, IDR detection | `eyepiece-pc/annexb.py` | done — reusable for assembling the `0x4A` video into access units |
| Hardware encode/decode selection (NVENC, QSV, AMF, VideoToolbox) | `eyepiece-pc/`, `mac/` | the encode side is done; the decode side for preview is new but small (a 1080p H.264 decode is light) |
| The "Goggles to PC / phone" UI tab | `docs/wip/u167-recv-tab.md` | the maintainer's WIP; this design is what fills it |

For the OTG path none of the DUML row is needed: the ingest and the stream-copy
recorder are in `tools/goggles-recv`, and the Annex-B and decoder rows serve the
preview. The LogicLink demux and the registration replies would be new code for the
phone-role path only.

## 4. Receiver architecture (as first drawn, for the phone-role path)

```
goggles (OTG / LiveView device mode)
   |  USB, computer is host
   v
[ingest]  read the liveview transport (RNDIS/IP or bulk, per the hardware check)
   v
[demux]   LogicLink "55 CC": channel 0x4A -> video, 0x49 -> control
   |                              (resync on the next 55 CC if a byte is lost)
   +-- control --> [duml]  answer identity 0x00/0x81 and heartbeat 0x00/0x88;
   |                      send the two 0x00/0x88 registration frames once
   v
[video]   concatenate 0x4A payloads -> Annex-B access units (annexb.py)
   +--> [record]  stream copy, no re-encode: MKV while recording (crash-safe),
   |              remux to MP4 on stop. Timestamps from arrival time; do not
   |              force -r unless the rate is confirmed (see 6.2).
   +--> [preview] hardware decode (D3D11VA / NVDEC / QSV / VideoToolbox)
        [obs]     optional: UDP MPEG-TS or SRT on localhost for OBS
```

Design notes:

- **Record by copy.** The Annex-B stream is already H.264; re-encoding would only
  add heat and loss. MKV while recording survives a crash; remux to MP4 on stop.
  This is what gogglecast does and what the PLAN asks for.
- **The burst.** An IDR is up to 45 back-to-back packets once a second. The
  ingest must queue the next read before the current packet arrives (third-eye
  sections 8.8 and 9.3); a bigger read buffer does not help, because a read never
  spans two transfers.
- **Joining mid-stream** costs at most about one second (wait for the next
  SPS+IDR). The UI should say "waiting for a keyframe", as gogglecast does.
- **Clean feed.** On Track A the OSD is baked in unless the goggles' own
  *Settings > Camera > Advanced Camera Settings > Camera View Recording* is on.
  A DUML switch for that setting was not found in the public sources; a candidate
  is the `dji_sdrs_agent` settings (a PLAN open question). Until then the guide
  is a one-line menu instruction.

## 5. Track B (read-only first)

Track B taps the air unit's own stream inside the goggles — clean (no OSD) and up
to 1080p100 / 60 Mbps with Goggles 3 + O4 Pro. The repo's own firmware study
already has the leads (PLAN): `zv900_app_liveview_test.sh`,
`libWorkModeLiveview.so`, `app_liveview_pipe.json`, `RequestIFrameForLiveView`,
`_on_event_hdvt_set_sdr_liveview_mode`, `dji_sdrs_agent`.

The first step is read-only and answers one question: **can the decoder input be
read without touching the picture in the goggles?** If yes, Track B is a second
ingest in front of the same demux/record/preview pipeline above. If no, Track A
is the whole story. This needs the project's service mode and a hardware session;
it is not started here.

## 6. What only hardware can answer

This design is written from public reverse-engineering and the repo's code. These
need a real Goggles 3 (and ideally an O4 Pro air unit) and are **not** claimed
here:

1. That the OTG / LiveView-sharing mode streams to our recorder at all. The transport
   itself is known from goggle-3-liveview's source: UDP, port 9003.
2. Whether the feed exceeds 1080p30 (gogglecast reports 59/60 fps "if the goggles
   send it"; third-eye measured 30). Whether that is the goggles' encoding mode
   or a firmware limit.
3. Latency — nobody has measured it (a PLAN open question).
4. Whether *Camera View Recording* can be toggled over DUML (for a clean feed
   driven from the PC).
5. The measured numbers the AGENT_PROMPT asks for: resolution, fps, bitrate,
   GOP/IDR interval, latency (stopwatch photo), CPU/GPU load, dropped frames over
   10 minutes, with the OSD on and off.

## 7. Suggested next step

A hardware session that runs `tools/goggles-recv`, confirms 6.1, and records one
10-minute clip by stream copy with the numbers from 6.5. After it: the preview and
the MKV/MP4 output, which can be written and tested without any goggles.

## Credits and licences

Protocol facts: third-eye (wllm-rbnt, MIT) PROTOCOL.md, read as a description;
gogglecast (Kristian-Buriasco, GPL-3.0-or-later) read-only, nothing copied;
goggle-3-liveview (knpuma, MIT). This project is AGPL-3.0-or-later. No code from
the GPL project is copied; the DUML and Annex-B pieces named in section 3 are
this repository's own.