# Latency stand: camera side (GoPro HERO13 over USB)

`gopro.py` drives a GoPro HERO13 Black over its wired USB HTTP interface
(Open GoPro HTTP API 2.0) for the glass-to-glass latency stand of
Shramko Goggles Link. Standard library only (Python 3.11+).

## How the stand is wired

- The GoPro sits in front of the laptop monitor. It frames the monitor and, at the
  side, one eyepiece of the DJI Goggles 3 (the light of the eyepiece is enough;
  it does not have to be in focus). Nothing depends on a fixed framing: the
  analysis finds the monitor and the eyepiece in each clip.
- The GoPro is connected to the same laptop by USB-C. Windows shows a network
  adapter "GoPro UsbNcm Host Device". The laptop gets `172.2X.1YZ.53` (or `.54`);
  the camera answers at `172.2X.1YZ.51:8080`. Over USB the camera also charges
  (status 2 = 4).
- The goggles are connected to the laptop by their own USB cable, as usual.
  This module never talks to the goggles.

## Commands

Run from the repository root. `--ip` skips discovery (or set `GOPRO_IP`).

```
python tools/latcam/gopro.py find                       # discover the camera, print model and firmware
python tools/latcam/gopro.py state                      # power, battery, card space, preset, resolution, fps
python tools/latcam/gopro.py keepalive --seconds 600    # keep the camera awake
python tools/latcam/gopro.py save saved.json            # save the current preset and video settings
python tools/latcam/gopro.py modes                      # list named modes
python tools/latcam/gopro.py set-mode hfr240-2.7k --save saved.json
python tools/latcam/gopro.py record --seconds 3 --dest clips/   # record, wait, download the clip
python tools/latcam/gopro.py start | stop               # manual shutter
python tools/latcam/gopro.py list                       # media on the card, oldest to newest
python tools/latcam/gopro.py download-newest clips/
python tools/latcam/gopro.py restore saved.json         # load the saved preset and write the settings back
```

`set-mode --save FILE` writes FILE only if it does not exist yet, so a second
`set-mode` cannot overwrite the original values with stand values.

## Modes (verified on HERO13 firmware H24.01.01.30.72, 2026-12-01)

| Name | Settings | Result |
|---|---|---|
| `hfr240-2.7k` (default) | 232=1 (16:9), 2=4 (2.7K), 234=0 (240) | 2704x1520 HEVC, 240000/1001 fps |
| `hfr240-1080` | 232=1, 2=9 (1080), 234=0 | accepted by the camera, not recorded yet |
| `hfr120-4k` | 232=1, 234=1 (120), 2=1 (4K) | the camera's original mode |

4K 16:9 offers only 120/60/30/24 fps; 240 fps needs 2.7K or 1080.
HERO13 uses setting 234 for the frame rate (legacy setting 3 is not supported).

## What the module never does

- No delete and no format: there is no such function, and `Camera.get()` refuses
  any path that contains `delete`, `format` or `erase`.
- No setting is changed before it is saved: `set-mode` needs `--save`.
- No firmware, date/time, Wi-Fi or Labs changes. No other USB device is touched.

## Tests

`tests/test_latcam_gopro.py` runs the module against a fake HTTP camera on
localhost (start, stop, list, download, set mode and restore, refused delete).
