# Goggles to PC: the liveview receiver (Track A, R1)

This is the first piece of the "goggles to device" feature
([docs/goggles-to-device](../../docs/goggles-to-device)): it takes the picture the
DJI Goggles 3 share over the USB cable and records it on a Windows PC without
re-encoding it. **Nobody has run it on real Goggles 3 yet**: if you do, please tell us
in [issue #229](https://github.com/AndriiShramko/shramko-goggles-link/issues/229).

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
- On the goggles: **Settings > About > "OTG Wired Connection to Computer"** (a
  submenu): open it and turn it on. DJI greys this setting out while the goggles are
  plugged into a computer: change it with the cable out, then plug in. (This is the
  mode that makes the goggles stream their liveview over USB.) Turn it off when you
  are done: whether the other direction, PC to goggles, starts with it on has not
  been checked.
- **"Share Liveview to Mobile Device via Wi-Fi"** on (5D button backward, third tile):
  knpuma's goggle-3-liveview says that in OTG mode it shares the picture over the
  cable, despite the name. The tile itself shows DJI's note "sharing liveview via USB
  not available when this enabled" (firmware 01.00.16.00): which one is right is not
  checked on our goggles yet. No picture after 10 seconds: switch that tile off and
  on again.
- Windows, with Python 3.
- After each goggles power-on, as Administrator: `setup-usb.ps1` below, so the PC gets
  the address the stream uses. Every power-on gives the goggles' USB adapter a new MAC,
  Windows makes a new network interface for it and the old address is gone (measured
  18.12, firmware 01.00.16.00).
- What comes through: on 18.12, with analog on the goggles' screen or with no drone, the
  goggles confirmed the session and sent 0 pictures. Camera View Recording (Settings >
  Camera > Advanced Camera Settings) was at its default, state unknown: on firmware
  01.00.16.00 that entry shows only while an aircraft is linked. Public projects
  (knpuma/goggle-3-liveview, AeroCrafter/Goggles3-Toolkit, gogglecast) report that with
  it on the stream is the goggles' own screen (OSD, menus, no drone needed); not yet
  checked on our goggles.

## How to run it

1. With the cable out, turn on "OTG Wired Connection to Computer" and "Share Liveview
   to Mobile Device via Wi-Fi" (see above). Then plug the goggles in.
2. Open PowerShell **as Administrator** in this folder and give the goggles' adapter
   its address (again after each goggles power-on):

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

In *OTG Wired Connection to Computer* mode the goggles appear as a RNDIS
network adapter and stream their liveview as H.264 Annex-B over UDP: the PC is
`192.168.60.1`, the goggles `192.168.60.2:9003`. `recv.py` subscribes to that stream
(`gui/recv/live_protocol.py`, the same code the program uses), reassembles it, and writes each piece of video to a file when all
of its packets have arrived. The recording is a copy: nothing is re-encoded. A piece
that never arrives whole is left out, and the tool says how many there were.

The session layer is a port of [goggle-3-liveview](https://github.com/knpuma/goggle-3-liveview)'s
`LiveProtocol.cs` / `UdpVideoReceiver.cs`, and `setup-usb.ps1` is adapted from its
`Prepare-Usb.ps1` (knpuma, MIT: [notice](goggle-3-liveview-LICENSE.txt)). Thank you,
knpuma. The record-by-copy approach is the one
[docs/goggles-to-device/PLAN.md](../../docs/goggles-to-device/PLAN.md) asks for.

## What is not done yet (the honest part)

- This records the stream and can share it (`--stream`, above) with a player; it has no
  preview window of its own, and it does not yet mux to MP4/MKV by itself (you run the
  one ffmpeg line above). Both are small
  next steps. The first second of the file may be broken until the first full picture.
- The numbers in [PLAN.md](../../docs/goggles-to-device/PLAN.md) (resolution, fps,
  bitrate, latency, dropped frames) have not been measured on real goggles yet -- this
  code has not been run against a physical Goggles 3. The protocol is verified against
  the reference implementation's own test vectors (`tests/test_goggles_recv.py`), and
  the receive-and-record path is verified end to end against a fake goggles, but the
  first real-hardware run is what turns this into the R1 milestone.
- Mac: not written yet, three open tasks: what a Mac sees when the goggles share
  their picture ([#263](https://github.com/AndriiShramko/shramko-goggles-link/issues/263), no code), this
  recorder for a Mac ([#262](https://github.com/AndriiShramko/shramko-goggles-link/issues/262)), a player
  and a recorder without goggles ([#264](https://github.com/AndriiShramko/shramko-goggles-link/issues/264)).
- Android is not started; the PC one comes first.