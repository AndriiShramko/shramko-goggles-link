# Credits for reused code

This file records third-party code reused (copied or ported) into this repository, so the
authorship is visible next to the files that reuse it. Licenses and pinned commits are in
[THIRD_PARTY.md](THIRD_PARTY.md) and [NOTICE](NOTICE); the community (code and help) is in
[CONTRIBUTORS.md](CONTRIBUTORS.md).

## DJI Goggles N3 PC-screen path

- **nitinbngowda / OpenN3Display** — <https://github.com/nitinbngowda/OpenN3Display> —
  GPL-3.0-or-later (commit `a5dc3e0`, v0.6.3). This is the user-confirmed project for showing a
  PC screen on the DJI Goggles N3, on firmware `01.00.0900`.
  - `orchestrator/n3_screen.py` (lane 187-n3-whole) ports OpenN3Display's whole PC-screen chain,
    step for step: `src/openn3display/stream_checks.py` (the ordered checks usb/adb/compat/analog/
    encoder/network), `src/openn3display/device.py` (session ADB, push the receiver with the SHA-256
    gate, stop the DJI screen, launch the receiver, wait for LISTEN, the driverless USB-ADB forward,
    restore the DJI screen) and `src/openn3display/streamer.py` (the H.264 Annex-B helpers `AUD`/
    `analyze_au`/`split_aus`, the `[u32 LE length][AU]` wire framing, the low-latency FFmpeg command
    line `build_ffmpeg_cmd`, and the capture -> frame -> send loop). It prefers the usb-adb
    "Plug and play" transport (no static IP, no Administrator). `orchestrator/n3_video0.py` is the
    earlier, superseded port of `streamer.py` and the device steps.
  - `orchestrator/n3_transport.py` (lane 187-n3-rework) ports OpenN3Display's developer-access
    bring-up `enable_adb_session`/`run_in_dji_services` (`src/openn3display/device.py`): it runs
    v0.6.3's exact enable command (`n3_screen.ENABLE_ADB_CMD`: `/data/dji/boot-adb.sh`, else the
    `sys.usb.config` toggle that adds `adb` to the USB gadget) over the MI_04 control interface via
    the blackbox command handler, so adb comes up over USB (no RNDIS network, no listener). This
    reaches a factory N3; the earlier stock-RNDIS enable did not.
  - `goggles-mods/dist-n3-video0/n3_video0_rx` is OpenN3Display's standalone receiver
    (`device/prebuilt/n3_video0_rx`, SHA-256 `e782bdf8…0689`), **rebuilt by us from source byte for
    byte** (NDK r26b, `goggles-mods/dist-n3-video0/build.sh`); no binary is taken from their repo.
    Corresponding GPL source sits next to it in `goggles-mods/dist-n3-video0/src/` (OpenN3Display
    `device/video0-rx/n3_video0_rx.c`, `v0_link.h`, `v0_rx_serve.h` at the pinned commit). We push
    it to our own folder `/data/local/tmp/shramko-n3/` (never their `odji`, so a separately
    installed OpenN3Display is untouched) with zero `/vendor` or `/system` writes, nothing at boot.
  - `windows-native/openn3display/n3_dxgi_nvenc.exe` is OpenN3Display's own PC sender (`host/dxgi-nvenc-sender/`, v0.6.3,
    unmodified): it captures the screen, encodes it on the NVIDIA card and sends it. It works with the last NVIDIA drivers
    of GTX 900 and GTX 10 cards, where FFmpeg does not. **Built by us from source** in our CI, byte for byte the
    same file as theirs; the source, the license and the build script lie next to it.
    `orchestrator/n3_encode.py` follows their `gpu_probe.py` and `streamer.py` (order of the encoders, how the sender is run).
  - The Intel step `qsv-sys` of `orchestrator/n3_encode.py` and `orchestrator/n3_video0.py` is the capture line that **barcu00** and **marfi1976** posted in
    [OpenN3Display #20](https://github.com/nitinbngowda/OpenN3Display/issues/20) (copy the picture to memory, NV12, then
    `h264_qsv`); both had the desktop in an N3 with it.

## Ideas and measurements (no code copied)

- **jakub-nev / dji-goggles2-usb-stream** — <https://github.com/jakub-nev/dji-goggles2-usb-stream> —
  GPL-3.0 (commit `3054ab3`, `crates/goggles-stream/src/stream.rs`, `idr_due`): goggles can ignore the key
  picture sent right as the session comes up, so it is repeated 0.5 s and 1.5 s later. Used in
  `orchestrator/bridge_goggles2.py` (`KEYFRAME_REPEAT_S`).
- **oxyp1e** — [eyepiece-pc issue #11](https://github.com/tinkerglass-org/eyepiece-pc/issues/11): on a Mac a
  `minimumFrameInterval` of exactly 1/fps loses the pictures that come a little early (86-90 of 100 a second);
  the shorter interval 1/(1.2 x fps) is the proposal there. **freepicheep** (Friedrich Stoltzfus), commit
  `a4f1c344` of his fork of this project (AGPL-3.0): a limit in front of the encoder, so that the rate never
  goes over the asked one. Used in `mac-app/app/Sources/GogglesLinkCore/CapturePace.swift`,
  `macos-native/sgl-capture.swift` and `mac/mac_capture.swift`; the rule is written anew.
- **LAP87 / OpenDJI** — <https://github.com/LAP87/OpenDJI> — MIT (commit `cd3c3d1`,
  `findings/firmware/zv300-firmware-matrix.md`): the analysis that the N3 update files up to `01.00.1300` do not
  forbid an older version. Said, with its limit, in `orchestrator/n3_firmware.py`, the window and
  `docs/n3-firmware.md`.
- **OpenN3Display issues** — [#13](https://github.com/nitinbngowda/OpenN3Display/issues/13): **Duocervisia** and
  **fandango333** (Radeon RX 580: `-usage lowlatency`, NV12 on the processor, `-bf 0`);
  [#34](https://github.com/nitinbngowda/OpenN3Display/issues/34): **CoderDesync** (RX 6600M: gdigrab where ddagrab
  is refused); **olezkas** in #20 (the same on an Intel and NVIDIA laptop, with a picture in an N3). Used in
  `orchestrator/n3_video0.py` (`LADDERS`) and `eyepiece-pc/eyepiece_pc.py` (`AMF_USAGES`).
- **Ammaar-Alam / goggles-bridge** — <https://github.com/Ammaar-Alam/goggles-bridge> — GPL-3.0 (PR #64 and commits
  `022bc62`, `83cafdb`, newer than the commit we carry): Intel Quick Sync as a fallback on Goggles 2 and Integra, and the
  capture and the download in one filter graph so that no pictures wait in FFmpeg's input queue. **windnorthwest**
  reported the 300 ms in its issue #63. Used in `orchestrator/bridge_intel.py` and `bridge_goggles2.py`
  (`intel_instead`); written anew.
