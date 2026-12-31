# n3_dxgi_nvenc: the PC screen sender for DJI Goggles N3

Source of `n3_dxgi_nvenc.exe`, the program that captures the PC screen (DXGI Desktop Duplication), encodes it on the
NVIDIA card and sends it to the receiver on the goggles (`goggles-mods/dist-n3-video0/n3_video0_rx`).

- Author: nitinbngowda, project [OpenN3Display](https://github.com/nitinbngowda/OpenN3Display), commit
  `a5dc3e0a7d5b23c7fd529337a36161dfc95c0b5a` (tag v0.6.3), folders `host/dxgi-nvenc-sender/` and
  `device/video0-rx/`. The files here are unmodified and keep their places, because the source includes
  `../../device/video0-rx/v0_link.h`.
- License: GPL-3.0-or-later (`LICENSE`). The project adds a permission under section 7 to combine this program with
  the NVIDIA display driver (its `THIRD_PARTY_NOTICES.md`, 1.1). `nvEncodeAPI.h` is NVIDIA's header, MIT, with its
  notice at the top of the file.
- Why it is here: FFmpeg 9.1, which we ship, asks the NVIDIA driver for NVENC API 13.1 (driver 610 or newer). The last
  driver for GTX 900 and GTX 10 cards stops at 13.0, so FFmpeg finds no encoder there. This sender asks the driver what
  it knows and speaks any API from 12.2 to 13.1 (`nvenc_api_ver.h`). It also handles laptops with two graphics cards,
  a dropped link, pictures that are too large for the receiver, and a new full picture when the goggles ask for one.

The program we ship is built by us from these files, in the job `n3-sender` of `.github/workflows/native-helper.yml`:
the official llvm-mingw 20261117 archive (SHA-256 checked) and `build.ps1` next to this file. The expected SHA-256 of
the result stands in `SHA256SUMS.txt`; the job stops when the build gives other bytes.
