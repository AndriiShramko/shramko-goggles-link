# Goggles to PC: the liveview receiver (Track A, R1)

This is the first piece of the "goggles to device" feature
([docs/goggles-to-device](../../docs/goggles-to-device)): it takes the picture the
DJI Goggles 3 share over the USB cable and records it on a Windows PC without
re-encoding it. **This Windows tool has not yet had its own run on real Goggles 3** — the
Mac native receive path built on the same protocol has been physically demonstrated (see
the native transport section below); if you run this tool on hardware, please tell us in
[issue #229](https://github.com/AndriiShramko/shramko-goggles-link/issues/229).

It is a small, self-contained tool. It is not part of the installed program: run it
from a copy of this repository. It does not use the project's service mode and puts no
file on the goggles. What it sends them is two kinds of small UDP packets: the request
for the stream (once a second until the picture comes, and again if the picture stops)
and an acknowledgement of each piece of video. On the PC it changes one thing, the IP
address of the goggles' own network adapter; `-Restore` (below) takes it off again.

## What it needs

- DJI Goggles 3, and a USB-C data cable. Unplug other DJI devices: they all look the
  same to Windows.
- Shramko Goggles Link and DJI Assistant closed: one program on the goggles' USB at a
  time.
- On the goggles: **Settings > OTG Wired Connection** on, and **LiveView sharing**
  on. (This is the mode that makes the goggles stream their liveview over USB.) Turn
  it off when you are done: whether the other direction, PC to goggles, starts with it
  on has not been checked.
- Windows, with Python 3.
- Once, as Administrator: `setup-usb.ps1` below, so the PC gets the address the
  stream uses.

## How to run it

1. Plug the goggles in and turn on *OTG Wired Connection* + *LiveView sharing*.
2. Open PowerShell **as Administrator** in this folder and give the goggles' adapter
   its address (once):

   ```
   powershell -ExecutionPolicy Bypass -File setup-usb.ps1
   ```

3. Record the liveview:

   ```
   python recv.py
   ```

   It writes a raw H.264 file `goggles-liveview-<timestamp>.h264` here and prints the
   live bitrate. Stop it with `Ctrl+C`. It does not need an Administrator window.

4. Play the file with VLC, or put it into an MP4 without re-encoding. The tool prints
   the exact line when it stops, with the picture rate it measured (a raw H.264 file
   stores no times, so without the right `-r` the film can run too slow or too fast):

   ```
   ffmpeg -r 30 -i goggles-liveview-<timestamp>.h264 -c copy out.mp4
   ```

To undo step 2, with the same goggles plugged in:

```
powershell -ExecutionPolicy Bypass -File setup-usb.ps1 -Restore
```

`python recv.py --help` lists the other options (`--record`, `--duration`,
`--no-record`, and the addresses, in case yours differ).

## Watch it live on this PC or on the local network (`--stream`)

`--stream URL` sends every piece of video, copied as it arrives (no re-encode), to a
network address as well as to the file. It needs ffmpeg on the PATH (or its path in
`SHRAMKO_FFMPEG`). Only MPEG-TS is implemented (`--stream-format mpegts`, the default).

```
python recv.py --stream udp://127.0.0.1:5000
```

Then watch it on the same PC with one of:

```
ffplay -fflags nobuffer -flags low_delay udp://127.0.0.1:5000
vlc udp://@:5000
```

OBS takes the same URL in a *Media Source* (untick *Local File*). To watch on another
device of the same network, put that device's address in the URL, for example
`udp://192.168.1.20:5000`. `--stream` works with `--no-record` too: then nothing is
written, and the run stops if the stream stops.

How it behaves:

- The bytes in the stream are the ones written to the file: ffmpeg only puts them into
  MPEG-TS (`-c copy`). Each picture is timed by when it arrived from the goggles.
- ffmpeg holds each picture until the next one starts, so the stream is one picture
  behind the file (seen on one PC with a test file; the delay with real goggles has
  not been measured).
- The stream never goes to the goggles: a URL with an address on the goggles' own
  network (the `/24` of `--host`, 192.168.60.x by default) is refused before anything
  starts. Only a written IP address is checked; a name is not looked up.
- The receiver never waits for the network. If ffmpeg falls behind by more than 120
  pieces (about two seconds at 60 a second), new pieces are left out of the stream
  (the file keeps them); the tool counts them at the end. If ffmpeg stops, the
  recording goes on without it.
- **Not checked on real goggles:** the picture quality and the delay of the stream on a
  real Goggles 3 have not been measured. It was checked end to end against a fake
  goggles sending a test H.264 file: a player decoded every picture.

## How it works

In *OTG Wired Connection* + *LiveView sharing* mode the goggles appear as a RNDIS
network adapter and stream their liveview as H.264 Annex-B over UDP: the PC is
`192.168.60.1`, the goggles `192.168.60.2:9003`. `recv.py` subscribes to that stream
(`live_protocol.py`), reassembles it, and writes each piece of video to a file when all
of its packets have arrived. The recording is a copy: nothing is re-encoded. A piece
that never arrives whole is left out, and the tool says how many there were.

The session layer is a port of [goggle-3-liveview](https://github.com/knpuma/goggle-3-liveview)'s
`LiveProtocol.cs` / `UdpVideoReceiver.cs`, and `setup-usb.ps1` is adapted from its
`Prepare-Usb.ps1` (knpuma, MIT: [notice](goggle-3-liveview-LICENSE.txt)). Thank you,
knpuma. The record-by-copy approach is the one
[docs/goggles-to-device/PLAN.md](../../docs/goggles-to-device/PLAN.md) asks for.

## The transport layer for a Mac (in user space, not run on goggles yet)

macOS has no RNDIS network adapter, so the same link is spoken in user space by
four small modules next to the ones above:

- `libusb_native.py` - the libusb-1.0 bindings (ctypes, no extra Python package),
  with a version floor of 1.0.30 and no USB string-descriptor read anywhere;
- `usb_transport.py` - one explicitly selected device (bus + port path, never
  "the first DJI device"), the two RNDIS interfaces claimed on the configuration
  that is already active (a kernel driver refuses the open and is never
  detached): the control interface E0/01/03 with an interrupt IN endpoint and
  the data interface 0A/00/00 (CDC Data) with a bulk IN+OUT pair, as recorded on
  a Goggles 3. RNDIS control transfers, and a fixed pool of bulk-IN transfers
  framed with `rndis_framing.py`; bounded buffers, idempotent close,
  cancel-and-reap cleanup that never frees or closes under an in-flight transfer;
- `rndis_usb_session.py` - the driver around the transport-independent session in
  `rndis_session.py` (PR #339): initialise, packet filter, keepalive, timeout
  recovery, halt, and Ethernet frames out to the caller;
- `udp_link.py` - the small piece of network edge macOS cannot provide: ARP and
  IPv4/UDP in both directions with correct checksums, so the same `LiveProtocol`
  as `recv.py` works unchanged.

Device-free tests: `tests/test_libusb_native.py` (the bindings run against a fake
libusb at the C boundary, `tests/fake_libusb_dll.py`), `tests/test_usb_transport.py`,
`tests/test_usb_transport_native.py` (the transport on the real bindings),
`tests/test_rndis_usb_session.py`, `tests/test_udp_link.py` and
`tests/test_rndis_usb_stack.py` (a whole session with a fake goggles: handshake,
confirmation, a video unit reassembled and its acknowledgement sent back).

The USB feasibility numbers and the interface layout above are the owner's measurements
in [issue #262](https://github.com/AndriiShramko/shramko-goggles-link/issues/262).
Live video reception through this native transport has since been demonstrated on real
Goggles 3 + O4 hardware (M1 MacBook Pro) during physical qualification of the earlier
integrated Mac receive candidates (`70a1996a` / `3830d3bf`): responsive live playback and
simultaneous native MP4 recording, acquisition in about 1.5 s, and a live framing
resynchronisation. Those results belong to the earlier tested candidates, not to this
reconciled head. A production receiver entry point now exists:
`mac-app/backend/gl_usb_bridge.py` builds this transport stack and feeds reassembled H.264
to the integrated receive pipeline (`mac-app/player-recorder`, `GogglesLinkReceive` /
`gl-receive`), which the native app runs in-process. Sustained-operation and
disconnect/reconnect qualification continue.

## What is not done yet (the honest part)

- This records the stream and can share it (`--stream`, above) with a player; it has no
  preview window of its own, and it does not yet mux to MP4/MKV by itself (you run the
  one ffmpeg line above). Both are small
  next steps. The first second of the file may be broken until the first full picture.
- The [PLAN.md](../../docs/goggles-to-device/PLAN.md) targets (resolution, fps, bitrate,
  latency, dropped frames): the Mac native receive path has been physically qualified on
  real Goggles 3 + O4 (1920x1080, 30 fps, an independently verified 390-frame / 13 s MP4)
  on the earlier integrated-pipeline candidates; sustained bitrate/latency/dropped-frame
  characterisation, and this Windows tool's own real-hardware run, are still outstanding.
  The protocol is verified against the reference implementation's own test vectors
  (`tests/test_goggles_recv.py`), and the receive-and-record path end to end against a
  fake goggles.
- Mac: the native receive path is now written — the USB/RNDIS transport and bridge
  ([#262](https://github.com/AndriiShramko/shramko-goggles-link/issues/262)), the receive
  library, player and recorder
  ([#264](https://github.com/AndriiShramko/shramko-goggles-link/issues/264), merged via
  #395), and the integrated receive pipeline with the app's receive tab (this draft). What
  a Mac sees when the goggles share their picture
  ([#263](https://github.com/AndriiShramko/shramko-goggles-link/issues/263)) is exercised by
  that receive path. The earlier "not written yet" tasks are superseded by that work; what
  remains is qualification, not missing components.
- Android is not started; the PC one comes first.