# T2 automatic tuning and latency (outline)

Superseded by the detailed lane files `t2-a-pipeline.md`, `t2-b-autotune.md`, `t2-c-latprobe.md`
(2026-12-01). Kept as the outline the lanes were written from.

Requirements: R21 (main part), R22 (core), R33. Starts after 1.3.0 is released. Detailed lane files are
written by the T2 lead from this outline and the pipeline / latency recon notes.

Evidence: on the laptop (Intel owns the 2560x1440 screen, RTX has no display) the product spends
~300 ms p50 from screen to socket; ffmpeg `-debug_ts` shows ~200 ms in scheduler queues before the CPU
scale filter, capture alone is ~35 ms, NVENC 4-5 ms. `ddagrab -> scale_qsv -> h264_qsv` costs
0.2 cores and leaves the RTX to the game. The goggles limit: 1920x1080, <= 100 fps, <= 60 Mbit/s CBR,
VBV 1-2 frames, IDR <= 1 MiB. `AccessUnitSplitter` adds one frame (waits for the next AUD).

## Lanes

| Lane | Owns | Delivers |
|---|---|---|
| t2-a-pipeline | `eyepiece-pc/eyepiece_pc.py` (`encoder_command`, `session`), `eyepiece-pc/annexb.py`, new `eyepiece-pc/capture_*.py` | GPU scale on the adapter that owns the screen; zero-copy QSV path on hybrids; owner without encoder: scale there, copy only 1080p nv12; capture never faster than the filter; AU sent when complete (frame-delimited output or PyAV, queue depth 1, drop old). Target: screen -> socket p95 <= 40 ms (latprobe fake). |
| t2-b-autotune | new `eyepiece-pc/autotune.py`, `eyepiece-pc/gpu_probe.py` (DXGI adapters, LUID, outputs, NVML temperature), settings file | Analysis at start (which GPU owns which monitor, which encoders open with full stderr), three presets (Latency / Simulator fps / Quality, table in the pipeline recon), linked limits (bits per pixel, goggles cap), step-down under load (100 -> 50 fps, bitrate -25 %) without dropping the link, `settings.json` per OS. Dual-GPU tests on the laptop with temperature logged (R33). |
| t2-c-latprobe | new `tools/latprobe/` (from recon prototype `latprobe.py`, `rawcap.py`), `eyepiece-pc/ep_protocol.py` additions | Screen-marker probe + PING/PONG clock fit + EP_FRAME join; `--target fake` as gate G9, `--target goggles` on the dev goggles; p50/p95/p99, duplicates, skips. Last stage: GoPro HERO13 stand (240 fps, control from `C:/dev/gopro-sync`) for the final number, one owner request. |

Order inside T2: t2-c first stage (fake target) lands early so t2-a can measure; t2-b consumes t2-a's
pipeline list through a contract `pipelines() -> [Pipeline(capture, scale, encoder, adapter_luid)]`.
Zeyphers' pose prediction: evaluated here only for the world-screen mode (does not reduce screen latency).

Unverified going in: segment B/C on goggles (bridge was busy during recon), why the GPU-scale variant
also measured ~300 ms, 165 Hz desktop vs 100 fps step, HEVC on goggles.
