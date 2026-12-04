# t3-a-web360-l0: capture-and-encode path on NVIDIA (latency stage L0)

Brief: `C:/dev/ggl-wt/review-20/brief20-lat-l0.md`. Branch `t3-a-web360-l0` from `de363de`. Not confirmed on goggles.

## Status

- [x] Step 1 diagnosis (main PC: RTX 4090 driver 616.92, Windows 10 19045, desktop 3840x2160 30 Hz, owner using the PC)
- [x] Step 2 search for a no-copy NVIDIA chain: none works with the bundled ffmpeg on this PC (numbers below)
- [x] Step 3 (partial): `scale_d3d11` option names fixed (`width`/`height`), tests + negative control; NVIDIA keeps
  the copy path through the unchanged probe fallback. The rate fix (capture rate = desktop refresh) is L6's call.
- [ ] Next stage (proposed): capture rate = desktop refresh rate on the copy path (see "Proposal"); live `latprobe`.

## ffmpeg used

Bundled `installer-out/dist/ShramkoGogglesLink/_internal/ffmpeg.exe`: `9.1-essentials_build-www.gyan.dev`, gcc 16.2,
`--enable-cuda-llvm --enable-cuvid --enable-d3d11va --enable-d3d12va --enable-ffnvcodec --enable-nvenc --enable-amf
--enable-libvpl` (no libplacebo, no vulkan, no opencl). Has `scale_d3d11`, `scale_d3d12`, `scale_cuda`, `pad_cuda`,
`hwupload_cuda`. `SHRAMKO_FFMPEG` (Shutter Encoder, N-113238, 2024) has no `scale_d3d11` at all. Cross-check build
`U:/Hermes/tools/ffmpeg-9.0.1-win32-x64/bin/ffmpeg.exe` (n9.0.1).

## Cause of the refusal (evidence: commands below, logs `U:/Temp/goggles-video/main-pc/l0/`)

1. `scale_d3d11` options are `width`, `height`, `format` (`-h filter=scale_d3d11`); the code wrote `w=`/`h=`:
   "Error applying option 'w' to filter 'scale_d3d11': Option not found" (the live log line). Fixed in this stage.
2. With the right names it still fails on this card: `[AVHWFramesContext] Could not create the texture (80070057)`,
   `Failed to configure output pad on Parsed_scale_d3d11_1` (trace). Same from `ddagrab`, from
   `testsrc2,format=nv12|bgra,hwupload` with `-init_hw_device d3d11va`, at 1080p->720p, with `format=bgra`, without
   `format`, positional `1920:1080:nv12`, and in ffmpeg 9.0.1. Not fixable from the command line.
3. `hwmap=derive_device=cuda`: "Failed to created derived device context: -40" (ENOSYS); `-init_hw_device cuda=c@d`:
   same -40. `hwmap=derive_device=d3d12va`: Invalid argument. So: no no-copy NVIDIA chain in this build.
4. `ddagrab` straight into `h264_nvenc` works (D3D11 bgra in), but NVENC has no resize: 4K out, receiver needs 1080p.

## What the copy chain costs per picture (ffmpeg to null or FLV pipe, no window, each 8-20 s)

`ddagrab` alone (`-c:v wrapped_avframe -fps_mode passthrough -t 8`): framerate 30 -> 30.0/s, 60 -> 60.0/s,
100 -> 62-66/s, 200 -> 65-67/s. The grabber itself cannot deliver 100 at 4K (ceiling ~65; Windows sleep quantum
15.6 ms is the likely cause, not proven). `dup_frames=0`: 2.6-3.0/s on this idle desktop (only real changes).
Adding `hwdownload,format=bgra` (33 MB per 4K picture): 41-42/s at 100 (one run 63/s: load-dependent); +CPU
bicubic+pad+nv12: 27/s (busy) to 51/s. Full copy chain with NVENC (`chains.py`, FLV pipe, capture stamp):

| chain at framerate 100 | out pictures/s | capture->packet ms p50 / p95 |
|---|---|---|
| today's copy (bicubic CPU) | 46.5-47.3 | 17.9-18.5 / 24.5-25.1 |
| CPU fast_bilinear | 52.2 | 17.3 / 22.7 |
| CPU scale kept bgra (NVENC converts) | 38.8 | 26.2 / 31.2 |
| 4K download -> hwupload_cuda -> scale_cuda | 40.5-42.4 | 19.8-20.8 / 26.6-27.2 |

At framerate 30: copy 25.3/s, fast_bilinear 27.1/s, dl_cuda 25.9/s; at 60: 31.2 / 31.4 / 33.1/s (the `-fps_mode vfr`
drop of pictures whose stamps collide in the 1/fps time base takes part of them; ms at 30/60 are quantised to
33/17 ms by that time base and are not used). Conclusion: the limit is the grabber (~65/s) and the 4K download
(~24 ms), not the CPU scale; moving the scale to CUDA does not help while the download stays.

## Answers for L6 (rate)

- 38 pictures/s with 838 skipped captures at a 30 Hz desktop: the program asks ddagrab for 100/s; ddagrab repeats
  each desktop frame (`dup_frames=1`) on its own timer, delivers ~65/s, the download + scale + vfr drop cut it to
  ~38-47/s, and these ticks are not aligned with the desktop's 30 presents: some presents are repeated, others are
  captured a tick late or overwritten before the next tick (the probe's "skipped").
- In-ffmpeg capture->packet is p50 ~18 / p95 ~25 ms; the live A p50 80 ms is mostly outside this chain (tick
  phase, pipe, reader, FreshQueue): L0's chain is not the whole hop.
- Proposal: request the desktop refresh rate (30 or 60) instead of 100 on the copy path: the grabber then delivers
  exactly that rate with no duplicates (30.0/60.0 measured) and the download keeps up at 30 (28/s measured with
  scale). 60 at 4K is at the edge (44-51/s with scale). Not run live; the effect on A is not measured.

## Not verified

- Goggles: nothing run live (rule 2). Not confirmed on goggles.
- 60 Hz desktop mode (the lead's live run does it; mode not changed here). Other NVIDIA cards and drivers: the
  texture failure may be driver-specific. AMD `scale_d3d11` with the new names: not measured (no AMD here). Intel
  unchanged (vpp_qsv untouched).
- The timer-quantum explanation for the ~65/s ddagrab ceiling is an inference, not measured.

## Commands (all with the bundled ffmpeg; full lines in `l0/chains.py` and the run logs)

`ffmpeg -filter_complex "ddagrab=output_idx=0:framerate=R[,CHAIN][v]" -map "[v]" -fps_mode passthrough
-c:v wrapped_avframe -t 8 -f null -`; NVENC runs: `python l0/chains.py SECONDS FPS NAMES` (FLV pipe with
`setpts=RTCTIME` stamp, product `_encoder_args`). Logs: `l0/run1.txt`..`run4.txt`, `pytest1.log`, `pytest2.log`.

## Checks

`ruff check` eyepiece_pc.py + test_encoder_command.py: All checks passed. Pipeline tests (7 files): 69 passed.
New test `test_scale_d3d11_uses_the_filter_option_names`: NEG OK on `HEAD` eyepiece_pc.py.

## Cost notes

- Most turns: proving that no GPU chain works (scale_d3d11 failed twice for two different reasons, then CUDA/D3D12);
  a brief that listed the bundled ffmpeg's filter options up front would save ~4 replies.
