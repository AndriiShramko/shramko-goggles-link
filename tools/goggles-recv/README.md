# Goggles to PC: the liveview receiver (Track A, R1)

This is the first working piece of the "goggles to device" feature
([docs/goggles-to-device](../../docs/goggles-to-device)): it takes the picture the
DJI Goggles 3 show and records it on a Windows PC, over the USB cable, with no root
and no re-encode.

It is a small, self-contained tool. It does **not** touch the main program, the
goggles' filesystem, or any settings except one IP address on the goggles' own
network adapter (and that is reversible).

## What it needs

- DJI Goggles 3, and a USB-C cable.
- On the goggles: **Settings > OTG Wired Connection** on, and **LiveView sharing**
  on. (This is the mode that makes the goggles stream their liveview over USB. The
  pilot still sees the picture in the goggles.)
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
   live bitrate. Stop it with `Ctrl+C`.

4. Play the file with VLC, or hand it to ffmpeg without re-encoding:

   ```
   ffmpeg -i goggles-liveview-<timestamp>.h264 -c copy out.mp4
   ```

To undo step 2 (put the adapter back the way it was):

```
powershell -ExecutionPolicy Bypass -File setup-usb.ps1 -Restore
```

`python recv.py --help` lists the other options (`--record`, `--duration`,
`--no-record`, and the addresses, in case yours differ).

## How it works

In *OTG Wired Connection* + *LiveView sharing* mode the goggles appear as a RNDIS
network adapter and stream their liveview as H.264 Annex-B over UDP: the PC is
`192.168.60.1`, the goggles `192.168.60.2:9003`. `recv.py` subscribes to that stream
(`live_protocol.py`), reassembles it, and writes the bytes it receives, in order, to
a file. The recording is a copy: nothing is re-encoded, so the PC stays cool and the
picture is exactly what the goggles send.

The session layer is a port of [goggle-3-liveview](https://github.com/knpuma/goggle-3-liveview)'s
`LiveProtocol.cs` / `UdpVideoReceiver.cs` (knpuma, MIT), the same session that project
validated against its macOS receiver. The record-by-copy approach is the one
[docs/goggles-to-device/PLAN.md](../../docs/goggles-to-device/PLAN.md) asks for.

## What is not done yet (the honest part)

- This records the stream; it does not yet show a live preview window, and it does not
  yet mux to MP4/MKV by itself (you run the one ffmpeg line above). Both are small
  next steps.
- The numbers in [PLAN.md](../../docs/goggles-to-device/PLAN.md) (resolution, fps,
  bitrate, latency, dropped frames) have not been measured on real goggles yet -- this
  code has not been run against a physical Goggles 3. The protocol is verified against
  the reference implementation's own test vectors (`tests/test_goggles_recv.py`), and
  the receive-and-record path is verified end to end against a fake goggles, but the
  first real-hardware run is what turns this into the R1 milestone.
- Mac and Android receivers are not started; the PC one comes first.