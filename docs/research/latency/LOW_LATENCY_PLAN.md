# Low-latency plan for the Goggles 3 (Eyepiece) path

**Status:** phases 0-4 are written as code (section 0). The new features are off by default; four sender bug fixes (F1, F6, F7, F11) are on for everyone.
- The PC side was tested on one Windows PC against a test stand-in for the goggles.
- The goggles side was tested in a simulator.
- **Nothing here was run on goggles.**

**Review basis**
- Reviewed: this repo at `82e70b0` (2026-12-04), natartos PR #5 at `f51ba1d` (the receiver), and goggles-bridge at `f153064` for comparison.
- `file:line` references in sections 1-4 point into those versions, i.e. before the changes described in section 0.
- Method: an AI agent (Claude Code, model Claude Opus 5.5) did a read-only code review in three independent passes: the PC sender, the goggles receiver and transport, and prior art. Every finding below was then checked by hand against the code and your own logs.
- The implementation and the measurements in section 0 were done the same way, with every result checked again.
- Every number is marked **measured** (from this repo's docs, file given, or from the run named) or **estimate**.

Scope: only the PC -> Goggles 3 video path and its latency. The safety rules of CONTRIBUTING.md apply to everything here: nothing touches `/system`, and goggles-side items go through the goggles-safety review.

## Summary

| | p50 | p95 | Source |
|---|---|---|---|
| Present -> display push, today | 43.0 ms | 51.7 ms | **measured**, `docs/wip/train-2-g8.md:107-110` (QSV zero-copy, 100 fps) |
| ... of it A (screen -> send, PC) | 35.9 | 44.4 | **measured**, same |
| ... B (send -> goggles receive, adb) | 3.9 | 4.9 | **measured**, same |
| ... C (receive -> display push, incl. decode 2.9) | 2.9 | 4.6 | **measured**, same |
| Push -> latch (not in the numbers above) | 5.8 | 10-11 | **measured** once at ~45-50 fps, `docs/wip/t2-s-live.md:37-39` |
| Latch -> light at mid-panel | ~4.9 | ~4.9 | **estimate** (1112 lines x ~9 us, `dispout.c:46-47`) |
| **Present -> light at mid-panel, today** | **~54** | **~67** | **estimate** (sum) |
| goggles-bridge on Goggles 2, camera, display-to-display | 12.1 | 16.0 | their `docs/LATENCY.md` |

Most of the gap to goggles-bridge is on the PC before the socket (A), not in USB (B) or in the goggles' decoder (C).

The VC8000D does not hold frames:
- submit -> output is 2.87 / 4.49 ms, while frames arrive every 10 ms (`train-2-g8.md:109-112`);
- this is thanks to `no_reorder=1` and no B-frames.

**New since the review (measured on one PC, section 0.2):** with the native sender of phase 2, segment A in the repo's own probe (G9) fell from 61.5-62.4 ms p50 (87-92 ms p95) to 17.8-18.8 ms p50 (41 ms p95).

Gains in the phase table are **estimates** until they are measured with the repo's own G9 / latprobe and a camera.

| Phase | What | Est. gain | Status (section 0) |
|---|---|---|---|
| 0 | Measure what is not measured today (latch per frame, camera) | tells where the rest is | EP_LATCH written; camera test needs goggles |
| 1 | Quick fixes: scale_d3d11 options, framing, NVML off the send thread, QSV low_power, newest-frame display slot | 15-25 ms p50 | done or settled; F1 hits a driver limit, F2 refuted |
| 2 | Native sender (capture -> GPU scale -> vendor SDK encode -> send, one packet = one message) | another 10-20 ms | done for Windows (`--capture native`); A -43 ms p50 **measured** |
| 3 | **Clock-free pacing**: oversampled source, disposable frames, "newest wins" slots before the decoder and the display. No timing coupling between PC and goggles | display wait 0-10 -> ~1.5-4 ms; fresher sim input; no 10 ms cliffs | done; simulator only |
| 3b | USB link: fewer bytes per frame, nothing hidden in buffers, own ADB host over WinUSB | 0.5-1.5 ms off B, no IDR spikes | credit window and receive without a copy done; own ADB host is a bench tool |
| 4 | **Scan-out window steering** on the goggles for head-tracked modes (pan desktop, 360 player) | head turn 60-100 ms -> ~5-15 ms | done as experimental `-X`; simulator only |

Target after phases 1-3 (**estimate**): present -> mid-panel light of ~19-24 ms p50 and ~29-36 ms p95, with the simulator itself running at 200+ fps.

Phases 3 and 4 were designed so that they do not need the techniques covered by the granted patents in section 5: clock coupling between devices, and quaternion/homography/LUT reprojection. Section 5 maps each claim element. This is an engineering reading of the claims, not legal advice.

## 0. What is implemented (2026-12-04)

The four sender bug fixes (F1, F6, F7, F11) are on for everyone. Everything else is opt-in.

**Without the new options, the product behaves as before:**
- the sender keeps its ffmpeg pipelines;
- the installer keeps shipping `goggles-mods/dist/`;
- a bridge that predates the features is never asked for them.

The sender asks for a goggles-side feature only when the bridge lists its bit in EP_INFO (`features`, the old `rsv` field).

### 0.1 Where each item lives

| Item | Code | Turned on by | Checked without goggles |
|---|---|---|---|
| Phase 0: EP_LATCH, capture -> latch per frame | patch 0001; `ep_protocol` (`EP_LATCH`, `EP_OP_LATCH`), `latency.FrameJoin.latch` | sender `--latch`, patched bridge | simulator; unit tests |
| Phase 0: capture time = `LastPresentTime` | `windows-native/sgl-capture-win.cpp` | `--capture native` | present -> record on stdout 3.4 ms average (0.2) |
| F1: `scale_d3d11` option names | `eyepiece_pc.GPU_SCALE`, `OWNER_SCALE`; probe errors now name the cause | always | the probe on an NVIDIA-owned 4K screen now fails for another reason (F1) |
| F2: framing | no change: the hypothesis was wrong (F2); the native path sends each encoder packet at once | - | measured |
| F6: NVML off the send thread | `gpu_probe.TempCache`, `autotune` reads `gpu_probe.cached_temps()` | always | unit tests |
| F7: QSV `-low_power 1` on the copy paths | `eyepiece_pc.probe`, `QSV_LOW_POWER` | always, when the probe opens it | unit tests only (no Intel GPU on the test PC) |
| F8: GIL switch interval | not changed: no gain measured (F8) | - | G9 |
| F11: `FreshQueue.get` timeout (new finding) | `eyepiece_pc.FreshQueue.get` | always | the test that hung before the fix |
| Phase 1: newest frame wins at the display | patch 0002 (`-W MARGIN`) | bridge option | simulator |
| Phase 2: native sender | `windows-native/`, `eyepiece-pc/native_sender.py`, `capture_win.py`, `flvdemux.NativeDemuxer` | `--capture native` | G9, `validate.py --sglf`, sender against the stand-in |
| Phase 3: disposable frames | helper `--ref-every`, SGLF flag bit 1, `FreshQueue` drops them without breaking the chain | `--ref-every N`, or `--pacing` (then 2) | `validate.py` checks the flag against `nal_ref_idc`; simulator |
| Phase 3: newest-wins receive queue, EP_CREDIT, EP_NEEDKEY -> IDR | patch 0003; `native_sender.CreditFlow`, `NativeControl` | `--pacing N`, patched bridge | simulator; stand-in |
| 3b: credit window (nothing hidden in buffers) | same | same | stand-in: never more than N pictures in flight |
| 3b: receive without a copy, `-R` nice | patch 0004 (also fixes a double free in the EP_VIDEO handler) | patched bridge; `-R N` | simulator |
| 3b: own ADB host | `orchestrator/adbhost.py`, `tools/adbhost/bench.py` | bench tool only; nothing in the product uses it | fake `adbd` tests; OpenSSL verifies the token signature; public key bytes equal `adb.exe`'s `adbkey.pub` |
| Phase 4: scan-out window steering, prediction to mid-panel | patch 0005 (`-X STEP`, `-Y`); `EP_VIEW`; helper `--pan --margin`; sender `--window-margin WxH` | bridge `-W .. -X ..`, sender options | simulator |
| Phase 4: pre-shear | helper `--pan-shear-ms` | helper option; the sender does not pass it yet | built, not measured |
| Phase 4: QP map for the margin | not done | - | - |
| Trying the patched receiver | `orchestrator/deploy_goggles3.py`: `SHRAMKO_GOGGLES_DIST`, `SHRAMKO_BRIDGE_FLAGS` | test switches, unset = no change | tests: a bad flag stops the run before anything reaches the goggles |

**Where to read more**
- [goggles-mods/patches/natartos-f51ba1d/README.md](../../../goggles-mods/patches/natartos-f51ba1d/README.md): the goggles-side patches, how to build them (`goggles-mods/build-lowlat.sh`), and a suggested order for a first try on goggles.
- [goggles-mods/sim/README.md](../../../goggles-mods/sim/README.md): the simulator.
- [windows-native/README.md](../../../windows-native/README.md): the native helper.
- [tools/adbhost/README.md](../../../tools/adbhost/README.md): the ADB bench.

### 0.2 Measured on one PC

**Setup**
- RTX 5060 Ti (driver 621.47), Windows 11, FFmpeg 8.1.1.
- One 3840x2160 monitor at 59 Hz, owned by the NVIDIA GPU.
- No goggles: the goggles' side was latprobe's fake receiver or the test stand-in.

| What | Result |
|---|---|
| G9 latprobe `--target fake --seconds 20`, segment A p50 / p95, runs alternating | native helper: 17.8 / 41.2 and 18.8 / 41.6 ms. Default ffmpeg pipeline (ddagrab copy path, h264_nvenc): 61.5 / 87.0 and 62.4 / 92.3 ms |
| Send rate in the same runs | native 60.5-62.9 pictures/s (one per desktop update on a 59 Hz screen); ffmpeg 47.2-50.8 of the 100/s asked for |
| Native helper, compose + convert + encode | 2.4-2.8 ms a picture |
| Native helper, desktop present -> record on stdout | 3.4 ms average, 16.4 ms max (mostly static desktop) |
| GIL switch interval 0.5 ms instead of 5 ms (F8), G9 A p50 / p95 | 61.6 / 93.8 and 63.9 / 92.6 ms, against 60.7 / 86.4 and 64.1 / 90.8 ms: no gain |

**About the G9 runs**
- The marker strip changed every 16.7 ms.
- On this screen, both paths sometimes saw the counter go backwards between pictures (ffmpeg 72-138 times a run, native 65-75). No capture path can cause that, so the strip is not reliable picture by picture here. Only A is compared; repeats and skips are not.
- The absolute A values may contain a marker share that is equal for both paths. The difference (about 43 ms p50) is the capture path.

The native helper's other numbers are in its [README](../../../windows-native/README.md).

## 1. Where a frame waits today (100 fps)

| # | Stage | Where | p50 / p95 ms | Basis |
|---|---|---|---|---|
| 1 | DWM shows the change at the PC monitor's next refresh | - | 0-1 refresh | estimate (outside A) |
| 2 | ddagrab samples a fixed 10 ms grid, not synced to DWM | `eyepiece_pc.py:301, 321` | ~5 / 10 | estimate; latprobe saw 711 repeated captures in 6129 frames (`train-2-g8.md:113`) |
| 3a | Copy path: hwdownload full desktop, CPU scale/pad, nv12 | `eyepiece_pc.py:320-322` | 9.7 / 17.1 (filter stage) | **measured** `t2-a-pipeline.md:220` |
| 3b | GPU path (vpp_qsv / scale_d3d11) | `eyepiece_pc.py:296-306` | ~1 | estimate |
| 4 | Encode | `eyepiece_pc.py:132-176` | NVENC 4.7 / 10.0 | **measured** `t2-a-pipeline.md:220` |
| 5 | Annex-B splitter releases frame N only when frame N+1's AUD arrives | `annexb.py:85-105` | **10 / 10** (20 at 50 fps) | strong (by construction; also the `flvdemux.py` docstring) |
| 6 | Python: regex scans, filler strip, queue hand-off, GIL (5 ms switch interval, ~8 threads) | `annexb.py:87`, `eyepiece_pc.py:964-1046` | ~0.5 / up to 5 | estimate |
| 7 | adb forward + USB | `deploy_goggles3.py:129-132` | 3.9 / 4.9 | **measured** |
| 8 | Receive, copies, decode, push | `eyepiece_bridge.c:494-516`, `hwdec.c:337-365` | 2.9 / 4.6 | **measured** |
| 9 | Display queue until latch | `dispout.c:112-150` | 5.8 / 10-11 at ~50 fps; **never measured at 100 fps** | **measured** (at 50 fps only) |
| 10 | Scan-out to mid-panel; DSI2DSI bridge and OLED | - | ~4.9; bridge/panel unknown | estimate |

Rows 2-6 sum to about 23-31 ms, against a measured A of 36-40 ms. So roughly 8-13 ms of A is not explained by the code. The most likely place is between the DWM present and Desktop Duplication handing the frame over, plus GPU queueing. DXGI's `LastPresentTime` per frame would show it (phase 0).

**Update (0.2): the gap is not in Desktop Duplication itself.** The native helper stamps each picture with `LastPresentTime` and has it encoded and on its stdout 3.4 ms later on average. So on that PC, the unexplained part of A sits in the ffmpeg path: the fixed sampling grid, the copy, the filters and the framing.

## 2. Findings, ranked

### F1. The zero-copy path never opens on NVIDIA- or AMD-driven screens (bug)

- `GPU_SCALE` and `OWNER_SCALE` use `scale_d3d11=w=%d:h=%d:format=nv12` (`eyepiece_pc.py:190-203`).
- `scale_d3d11` has no `w`/`h` options: FFmpeg 8.1.1's `ffmpeg -h filter=scale_d3d11` lists only `width`, `height` and `format`. Your G8 log shows the failure: *"Error applying option 'w' to filter 'scale_d3d11': Option not found"* (`train-2-g8.md:91-92`).
- So every NVIDIA- or AMD-driven desktop falls back to the copy path: 9.7 / 17.1 ms in the filter stage and ~2.6 CPU cores (**measured**, `t2-a-pipeline.md:220, 394`).
- Fix: `scale_d3d11=width=%d:height=%d:format=nv12` in both tables. Keep FFmpeg >= 8 bundled (7.1 has no such filter, comment at `eyepiece_pc.py:186-189`). The 16:9-only limit stays (no GPU pad) until phase 2.

**Result (done, and a second limit found):**
- The option names are fixed.
- On the test PC's NVIDIA-owned 4K screen the filter then fails one step later: *"Could not create the texture (80070057)"*, also with `format=bgra`. `scale_d3d11` always asks for its output as texture arrays bound for render target and video encoder, and this driver refuses them.
- The probe reports that line now: it used to drop it, because the line contains neither "error" nor "fail". The copy path is then used, as before.
- AMD was not tried. On a driver that accepts the textures, the fixed names are what opens the path.
- The native helper (phase 2) does not depend on this: it scales with the D3D11 video processor, and it also letterboxes, so it is not limited to 16:9.

### F2. One frame of waiting in the Annex-B framing

- `AccessUnitSplitter.feed` can only cut frame N at the next AUD (`annexb.py:85-105`): +10 ms at 100 fps and +20 ms at 50 fps (the x264 path), on every frame. Your own `flvdemux.py` docstring says the same.
- FLV framing was measured worse: p95 131.7-133.8 against 49.5-54.5 ms (`t2-a-pipeline.md:451`). The cause was not found (436-441).
- Hypothesis (unverified at review time):
  - the capture stamp `setpts=(RTCTIME-...)` clears the link frame rate, so the encoder's time base comes from the frames (microseconds);
  - the encoder would then derive ~10^6 fps from it and budget its CBR accordingly, starving the pictures.

**Result: the hypothesis is wrong.** Test PC, NVENC copy path, the product's own `encoder_command`, 300 frames each:

| | Encoder sees | Bytes per AU, p50 | Bytes per AU, max |
|---|---|---|---|
| Annex-B | 100 fps, 100 tbn | 25 000 | 49 737 |
| FLV | 100 fps, 1k tbn | 25 001 | 88 789 |

- The rate control budgets for 100 fps in both. FLV's frames are not starved.
- Why FLV measured worse in t2-a stays open. Its largest frames are bigger, but that alone does not explain 80 ms.
- The framing question does not exist on the native path: each encoder packet is one record and goes out at once. That is part of the A difference in 0.2.
- The ffmpeg default stays Annex-B.

### F3. The display wait is not measured, and at 100 fps it is unknown

- The product's total stops at "display push" (`latency.py:36`, `PANEL_NOTE`). `-M` (push -> latch) is on only with `SHRAMKO_RX_METRICS=1` (`deploy_goggles3.py:754-756`), and it was measured once, at ~45-50 fps.
- The conclusion "the display FIFO is not the 60 ms term" (`t5-a-player360.md:446`) comes from that ~50 fps run. At 50 fps into a ~100 Hz panel a FIFO cannot back up, so the conclusion does not carry over to 100 fps.
- The display queue is a FIFO, 6 deep (`dispout.c:112-117`). When it is full, `push_frame` returns -1001 and the bridge drops the **newest** frame (`hwdec.c:204-209`), keeping the older ones. With a 100 fps sender on a ~100 Hz panel:
  - PC slightly faster than the panel: the queue can fill, up to +40-50 ms, and the newest frames are dropped;
  - PC slightly slower: a backlog from arrival jitter drains only at the rate difference (e.g. 0.25 frames/s).
- G8 at 100 fps: `pushed 6000 / returned 5998` (`train-2-g8.md:103`), i.e. 2 frames held at the sampled moments, and 5-8 `-1001` per run (`train-2-g8.md:100`). So the queue was not full when sampled. What happens between samples, and what the wait is in ms at 100 fps, is not measured.
- Fix: measure per frame (phase 0), then add the newest-frame slot (phase 1), which bounds the wait whatever the clocks do.

**Status:** EP_LATCH (patch 0001) and `-W` (patch 0002) are written. In the simulator, with a stock FIFO and a PC at 100.3 fps, receive -> latch is 39.6 ms; with `-W 2000` it is 9.6 ms (simulated, `goggles-mods/sim`). The real number needs goggles.

### F4. Three clocks that are not related

- The PC monitor / DWM (60-240 Hz), ddagrab's 100 fps grid, and the goggles panel (~100 Hz, 10.00 +- 0.03 ms per refresh from `-M`, `t2-s-live.md:39`) all run on their own.
- Cost:
  - 0-10 ms of phase wait at the panel (p50 5.8 **measured**);
  - 0-10 ms at the capture grid;
  - uneven cadence of a 60 Hz or 144 Hz desktop on a 100 Hz panel;
  - the queue behaviour of F3.
- Fix: phases 2 and 3. Phase 3 does **not** couple the clocks (see section 5); it makes the phase irrelevant instead.
- **Status:** the native helper is event-driven: one picture per desktop update, no fixed grid. The goggles-side slots are patches 0002 and 0003.

### F5. Periodic IDR, no IDR on demand

- A running ffmpeg cannot be asked for an IDR (`eyepiece_pc.py:797-798`). So:
  - keyframes are periodic, squeezed into a 1-2 frame VBV: a quality pulse at each keyframe, or a frame over the 1 MiB cap;
  - any dropped frame skips everything up to the next IDR (`eyepiece_pc.py:833-854`). That is a freeze of up to one keyframe period (1 s by default, `--keyframe-seconds`), and ffmpeg is restarted if no IDR comes within 2 periods;
  - the receiver drops 99-199 frames at every start while it waits for an IDR (`train-2-g8.md:100`);
  - every autotune step kills and respawns ffmpeg (`eyepiece_pc.py:1650-1664`).
- Fix (phase 2): an encoder SDK with:
  - a forced IDR on request (trigger: the receiver's `dropped` count or a new `EP_NEEDKEY`);
  - optional intra refresh;
  - bitrate/fps reconfigure without a restart.
- **Status (native path):**
  - an IDR on request when the queue breaks or when the goggles send EP_NEEDKEY (stand-in: the IDR goes out within the same 10 ms);
  - an IDR when a pause ends;
  - `bitrate` and `fps` reconfigure without a reset;
  - VBV in whole frames (`--vbv-frames`).
- Intra refresh is not done.

### F6. NVML start/stop on the send thread

- The send loop asks the plan every second (`eyepiece_pc.py:1634-1641`).
- The step policy reads the GPU temperature (`autotune.py:468-490`) through `gpu_probe.gpu_temps`. That runs `nvmlInit_v2` ... `nvmlShutdown` in a thread and joins it for up to `BUDGET_S = 2.0` s (`gpu_probe.py:20, 28-47, 238-268`).
- That is a blocking call on the thread that sends frames, every ~3 s on NVENC sessions. The size of the stall was not measured (nvmlInit is typically tens of ms).
- Fix: read temperatures on a background thread every few seconds; the policy reads the cached value.
- **Done:** `gpu_probe.TempCache`. Its `get()` never waits, and it keeps the last value when a read fails.

### F7. QSV copy path without `-low_power`

- `-low_power 1` (VDEnc) is added only on the zero-copy path (`eyepiece_pc.py:303-306`). There it measured 43 / 56 ms, against 54-57 / 67-157 without it.
- The QSV copy path measured 177.9 / 193.1 ms (`t2-a-pipeline.md:257`), against 40 / 53 for NVENC on the same copy path. VDEnc is the obvious first suspect; not proven.
- Fix: probe-gated `-low_power 1` on the QSV copy path too. Old iGPUs without VDEnc fail the probe and keep VME.
- **Done:**
  - the probe tries `-low_power 1` first and remembers the answer per ffmpeg path;
  - if that probe fails, it probes again without the option;
  - a probe that got no frames at all is not repeated.
- Not measured: the test PC has no Intel GPU.

### F8. Python on the hot path

- Small at p50, visible at p99:
  - whole-buffer regex scans per chunk (`annexb.py:87`);
  - `is_idr` + `strip_filler` copies;
  - ~8 threads with the default 5 ms GIL switch interval;
  - one ffmpeg spawn per keyframe for the idle dim (`eyepiece_pc.py:896-961`);
  - NVENC CBR filler (~80 % of bytes per your comment in `annexb.py:31`) going through the pipe only to be stripped.
- Interim idea: `sys.setswitchinterval(0.0005)`, and capped VBR instead of CBR to avoid filler.
- Real fix: phase 2.

**Result:** the switch interval gave no gain in G9 (0.2), so it is not changed. On the native path the helper writes capped VBR (no filler), and Python only reads whole records.

### F9. Transport: keep adb for now

- B is 3.9 / 4.9 / 6.2 ms (**measured**). About 1-1.5 ms of it is the wire, for a ~40-50 KB frame on USB 2.0.
- RNDIS exists only in the goggles' stock mode. In service mode, Windows sees serial + ADB only (your PnP notes, `train-2-g8.md:29-31`). Switching the gadget configuration ends adbd's cgroup, and the whole session with it (`t2-s-live.md:42-64`).
- A FunctionFS bulk function + WinUSB would bring B to ~1-1.5 ms, at the cost of a new USB composition and driver binding. Not worth it before phases 1-3.

### F10. Receiver details (small)

- Three copies per AU: malloc + recv, memmove, and memcpy into ION (`eyepiece_bridge.c:501-513`, `hwdec.c:354`). recv can go straight into a free stream buffer (reserve it like `hwdec_submit` does), then `decstrm`.
- `vlog` (fprintf + fflush + socket send) runs on the decoder callback thread every 600 pushes (`dispout.c:262-264`). With `-M` it also runs inside `metrics_report` while holding `o->mu`, which blocks `on_pop` too (`dispout.c:159-171`). Move logging off these threads.
- Docs vs code: the default VOP mask is 1 (`eyepiece_bridge.c:43`), but the usage text says `plane:3` (`eyepiece_bridge.c:602`). The reclaim logic is single-VOP only (`dispout.c:141`), so `-O plane:3` would leak decoder buffers on display drops.
- **Status:**
  - The copies and the logging are done in patches 0004 and 0001.
  - Patch 0004 also fixes a double free: an EP_VIDEO message with `-V` (head tracking only), or one too short to hold an AU, was freed twice.
  - The VOP mask text is not changed.

### F11. `FreshQueue.get` could block its caller for as long as pictures kept coming (new; fixed)

Found while testing pauses with the native helper.

- `get(timeout)` restarted its timeout after every new picture, so it could block indefinitely in two cases:
  - pictures kept arriving but could not go out (waiting for an IDR, or a pause);
  - and the loop that calls it never ran its other work.
- That other work is the pause picture, the ping, the restart check, and the IDR request when a pause ends.
- Now the timeout counts from the call.
- A test that hung before the fix is in `tests/test_native_sender.py`. A second test asks the helper for an IDR when a pause ends.

## 3. Phases 0-2

### Phase 0: measure what is not measured (hours)

1. Run G9 / latprobe at 100 fps with `SHRAMKO_RX_METRICS=1` for 10 min and keep the `dispout[M]` lines.
2. Add a goggles -> PC statistics message per latch, e.g. `EP_LATCH {u64 t_latch_dev_us, u64 pts}`:
   - fill it from `on_pop` (`dispout.c:118`), but send it from a normal thread, not from the display callback;
   - join it in `latency.FrameJoin` for send -> latch per frame, and counts of repeated and dropped frames;
   - the clock fit is already good enough (drift 3.0 ppm, residual max 0.138 ms, `train-2-g8.md:111`).
   This is measurement only: nothing on either side changes its timing from it (see section 5).
3. Try `EYEPIECE_DISP_TS=keep|zero|now` (`dispout.c:233-245`). Today the display timestamp field holds the PC's pts, on the PC's clock. If the display schedules by it, it could hold frames. Phase 3 wants `zero` or `now` anyway.
4. A 240 fps camera test, the way goggles-bridge does it (their `docs/LATENCY.md`), so that the two projects can be compared on the same terms.
5. Read `LastPresentTime` from Desktop Duplication to explain the 8-13 ms gap in A.

Done when: you know whether F3 costs 0 or 40 ms at 100 fps, and the camera number exists.

**Implemented:**
- Item 2 is patch 0001 plus the sender's `--latch`. The stats line then shows `capture->latch p50 / p95`.
- Item 5 is the native helper (0.2).

Items 1, 3 and 4 need goggles.

### Phase 1: quick fixes (days)

- F1 option names (`width=`/`height=`).
- F2 framing: run the three checks; then FLV without the stamp, or AVI, as the default.
- F6 NVML on a background thread.
- F7 probe-gated `-low_power 1` on the QSV copy path.
- Goggles side, **newest frame wins** at the display (goggles-safety review needed):
  - keep at most one decoded frame waiting that the display has not got yet;
  - a newer decoded frame replaces the waiting one, which goes straight back to the decoder;
  - push the waiting frame when `on_pop` reports that the display took the previous one, from a helper thread (not inside the callback);
  - this replaces "drop the newest on -1001" (`hwdec.c:204-209`) and bounds the display wait to about one refresh.

Done when: G9 A p50 drops by >= 10 ms on NVIDIA (copy path gone) and by one frame on every encoder; push -> latch at 100 fps stays within one refresh for 10 min.

**Implemented:** F1, F6 and F7 as described; F2 settled (the hypothesis was wrong; see F2).

Newest frame wins is patch 0002, `-W MARGIN`:
- the waiting frame is pushed MARGIN µs before the next refresh;
- the refresh is predicted from the display's own pops, so the bridge adds no timing of its own.

On the test PC the NVIDIA zero-copy path still does not open (F1). The A gain on NVIDIA comes from phase 2 instead.

### Phase 2: native sender (weeks)

A small native helper (C++ or Rust) does capture -> scale -> encode -> framing. Python stays the launcher, the control and the stats.

1. **Capture**: Desktop Duplication on the adapter that owns the screen. It waits for each new frame instead of sampling a fixed grid, with pts from `LastPresentTime`. Windows.Graphics.Capture as fallback. Optional: a virtual monitor (an IddCx driver, or an existing virtual display driver; goggles-bridge documents one in `docs/VIRTUAL-DISPLAY.md`) at 1920x1080 and a **high** refresh rate (phase 3 wants 200-240 Hz, not 100 Hz). No scaling then.
2. **Scale**: one D3D11 VideoProcessor pass, BGRA -> NV12 1080p with letterbox (this also fixes the 16:9-only limit).
3. **Encode**: the NVENC / AMF / oneVPL SDKs directly, D3D11 input, synchronous, 1 reference, no B-frames, one slice. Forced IDR on request, optional intra refresh, reconfigure without a restart, and the 1 MiB cap as the encoder's max frame size instead of dropping frames afterwards.
4. **Send**: each encoder packet is one frame: 8-byte EP header, sent from a native thread.
5. **First step with almost no Python change**: the helper writes the same `SGLF` records that `flvdemux.NativeDemuxer` already reads for the macOS helper (`flvdemux.py:111-136`).

Done when: A <= ~10 ms p50 / ~18 ms p95 on NVENC (**estimate**).

**Implemented:** `windows-native/sgl-capture-win` ([README](../../../windows-native/README.md)), wired in as `--capture native`. It covers:

| Plan item | What the helper does |
|---|---|
| Capture | Desktop Duplication, event-driven, `LastPresentTime`; the cursor drawn on a copy |
| Scale | the D3D11 video processor with letterbox (BT.709 limited range) |
| Encode | NVENC on the same D3D11 device, or a Media Foundation hardware encoder; capped VBR; VBV in whole frames; IDR on request; reconfigure without a reset |
| Send | step 5: SGLF records to the Python sender |

Measured (0.2): A 17.8-18.8 ms p50 / 41 ms p95 in G9, against 61.5-62.4 / 87-92 for the ffmpeg pipeline on the same PC.

The ~10 ms target is not reached there. The absolute numbers on that PC may contain a share from the marker strip that is equal for both paths (0.2), and the screen runs at 59 Hz.

Not done:
- Windows.Graphics.Capture;
- AMF / oneVPL SDKs directly (AMD and Intel go through Media Foundation);
- a native send thread;
- intra refresh.

### Note on the native sender and the 1-reference rule

- NVENC (and NVIDIA's Media Foundation encoder) write `pic_order_cnt_type = 2`.
- With that type, two non-reference pictures in a row would get the same order count, which H.264 7.4.2.1.1 forbids.
- So with these encoders the helper allows at most one non-reference picture between references (`--ref-every 2`), and `validate.py --sglf` rejects a stream that breaks the rule.
- Phase 3's "one reference frame every 2-4 frames" is therefore 2 with NVENC.

## 4. Phases 3-4: the new parts

### Phase 3: clock-free pacing ("oversample, show the newest")

The usual answer to F4 is to lock the sender's clock to the display's clock. That is exactly what the patents in section 5 claim, and it has a weak spot of its own: a frame that misses its slot costs a whole refresh.

This design goes the other way: **neither side ever changes its timing because of the other**.
- The panel keeps its stock fixed refresh.
- The PC produces frames at its own rate.
- The phase between them stops mattering, because the source runs much faster than the panel and the panel always takes the newest frame.

1. **Oversampled source.**
   - The simulator runs uncapped, or capped well above the panel rate (200 fps or more, as far as the PC can render it; check per sim).
   - For the desktop: a virtual display at 1920x1080 and a high refresh rate (e.g. 240 Hz).
   - The capture is event-driven (every new frame, phase 2). Each frame is encoded (1 ref, no B, one slice) and sent at once.

   A frame shown at a latch is then at most about one *source* period old, instead of one *panel* period:
   - wait at the display: uniform 0-4.2 ms at 240 fps (p50 ~2.1, p95 ~4.0) instead of 0-10 ms;
   - a late frame costs one source period (~4 ms), not a whole refresh (10 ms): no cliff;
   - the sim reads the sticks every ~4 ms instead of every 10 ms, so stick -> present drops too (not counted in the present -> light table below).
2. **Disposable frames.** The sender marks the frames between reference frames as non-reference: H.264 `nal_ref_idc = 0`, in the standard since 2003. NVENC can write them through its SDK (temporal layers); this is to be verified per vendor.
   - Example: one reference frame every 2-4 frames. NVENC allows at most 1 in 2; see the note at the end of section 3.
   - Each frame still has exactly one reference, so the "1 reference frame" rule holds.
   - Nothing ever refers to a non-reference frame, so it can be thrown away unseen at no cost.
3. **Two "newest wins" slots on the goggles, no timing at all:**
   - *before the decoder*:
     - reference frames are always decoded, in order;
     - non-reference frames wait in a single slot, and a newer one replaces the waiting one;
     - whenever the decoder is free it takes a reference frame first, otherwise the newest non-reference frame;
     - the decoder therefore runs at most back to back (~2.9 ms per frame, ~345 fps) and never queues: at any source rate it works on the freshest picture it can finish;
   - *before the display* (from phase 1): one decoded frame waits, a newer one replaces it, and the display takes it at its own stock latch.

   The goggles never look at a time sent by the PC to decide when to show a frame (`EYEPIECE_DISP_TS=zero` or `now`), and nothing goes back to the PC to change its timing.

   With these two slots the source rate can go as high as the PC renders. The display wait shrinks like `1 / (2 x source rate)` until it is bounded by the decoder's own cadence (~1.5 ms average at ~345 decodes/s).
4. **Flow control by buffers, never by time.**
   - The receiver reports how many stream buffers are free: a plain credit count, like a TCP window.
   - With no credit, the sender skips the next *capture*, never an encoded frame, so the reference chain stays intact.
   - Credits carry no timestamps and never move the capture or encode moment; the PC's frame timing stays the game's own.
   - Bonus: frames can no longer pile up unseen in socket or adb buffers (see 4b).
5. **Graceful fallback.** With a slow source (a sim at 60 fps) this degrades to today's behaviour (a wait of up to one panel period); nothing breaks. The launcher can tell the user: "uncap the sim, or cap it at 200+ fps, for the lowest latency".

Why this is better than a phase lock here, not just different:

| | Phase lock (avoided, see section 5) | Clock-free oversampling |
|---|---|---|
| Wait at the display | ~1.5 ms fixed, +10 ms when a frame misses its slot | 0-4.2 ms at 240 fps (p50 ~2.1), ~1.5 average at 345+ fps; a late frame costs ~3-4 ms |
| Stick -> present in the sim | sim paced to the panel (10 ms steps) | sim at the source rate (~3-4 ms steps) |
| Needs low PC jitter | yes (~1-2 ms), or it misses slots | no |
| Coupling between PC and goggles | yes | none |
| Decoder load | panel rate | bounded by the slots, never above capacity |
| Cost | PLL and scheduling code on both sides | higher encode rate (NVENC's published 1080p throughput is several hundred fps per engine; verify per GPU), 1.3-1.8x bitrate (estimate), two slots in the receiver |

To verify on a device:
- that the HAL accepts non-reference frames, and that skipping them before `decstrm` leaves the decoder state intact;
- the decode time of small P frames (it may be well under 2.9 ms);
- adb throughput at 60-80 Mbit/s;
- encoder support for non-reference frames per vendor (NVENC done, with the limit above; QSV/AMF to check).

**Implemented:**
- Patch 0003 (`EP_OP_PACING`, `EP_CREDIT`, `EP_NEEDKEY`, `-P N`).
- On the sender: `--pacing N` and `--ref-every N`.
- `native_sender.CreditFlow` turns credits into the helper's picture budget, `max(written, done + window - (sent - consumed))`: counts only, no times.
- The display slot is patch 0002.

Simulated with the fake HAL (10 ms refresh, 2.9 ms decode; not a device measurement):

| Case | Receive -> latch, mean |
|---|---|
| `-W 2000`, pacing, one reference in 2 or 4, PC at 240 fps | 8.1 ms, no queue growth |
| Same, PC at 360 fps | 8.7 ms, 718 superseded pictures skipped |

### 4b. Getting the most out of the USB link

B is 3.9 / 4.9 / 6.2 ms (**measured**) for frames of roughly 25-50 KB.
- On USB 2.0 high speed, the wire itself carries about 35-40 MB/s in practice (**estimate**; the Goggles 3 link speed is not recorded in the repo).
- So **every 40 KB on the wire is about 1 ms**.
- The rest of B is the relay: PC loopback -> adb.exe -> USB -> adbd -> goggles loopback.

1. **Fewer bytes per frame for the same picture.**
   - Oversampling (phase 3) makes each frame a smaller difference.
   - No periodic IDR: intra refresh plus an IDR only on request (F5). A 300 KB IDR is ~8 ms on the wire by itself.
   - The encoder's own max frame size instead of the 1 MiB drop after the fact.
   - The ROI/QP map for the phase-4 margin.
2. **Nothing hidden in buffers.**
   - Today a stalled link fills the loopback socket and adb.exe before Python's `FreshQueue` can notice, so old frames still go out later.
   - The credit window of phase 3 caps the frames in flight end to end (e.g. 2).
   - A native sender also keeps a small `SO_SNDBUF`.
   - One buffer per frame (header + payload in one write), and `TCP_NODELAY` as today.
3. **Own ADB host in the native sender** (no USB re-configuration; adbd on the goggles unchanged).
   - The sender talks the ADB protocol over WinUSB itself: `A_OPEN` of `tcp:42420`, then one `A_WRTE` per frame. That replaces the path through the PC loopback and adb.exe: one process hop and one socket fewer.
   - Prior art: ya-webadb / Tango implement an ADB host over WebUSB.
   - Conditions:
     - adb.exe must release the interface while streaming;
     - the launcher's own adb commands (keep-alive, watchdog) must go through the same connection, as extra shell streams.
   - ADB lets a stream have one `WRTE` in flight until the `OKAY` comes back (Android 9's adbd has no delayed-ack feature). So at very high frame rates, measure that round trip.
   - Estimate: 0.5-1.5 ms off B. Measure before building all of it.
4. **Receiver**: recv straight into the decoder's stream buffer (F10), real-time priority for the receive and decode threads, and no logging on them.
5. **Not now**: RNDIS, which exists only in stock mode; re-configuring the gadget ends the session (F9). The service-mode CDC-ACM serial port is already enumerated, but the Linux gadget serial driver moves data in small requests, so its throughput is doubtful. Find out read-only which process owns `/dev/ttyGS*` before thinking about it.

**Implemented**

| Item | Status |
|---|---|
| 1: fewer bytes per frame | The helper has the IDR on request and capped VBR without filler. Intra refresh and the QP map are not done. |
| 2: nothing hidden in buffers | The credit window (`--pacing`). |
| 3: own ADB host | `orchestrator/adbhost.py` (WinUSB, plus libusb on Linux/macOS) with `tools/adbhost/bench.py`. It compares echo, upload and EP_PING round trips through the adb server and through the own host. It is a bench tool only, so its numbers decide whether wiring it into the sender is worth it. Its protocol was checked against a fake `adbd` (separate transfers, zero-length packets, one write in flight, checksums for old devices). Not run against goggles. |
| 4: receiver | Patch 0004: receive without a copy; `-R N` lowers the nice value of the receive, decode and display threads. It stays in the normal scheduler class, so a busy thread cannot starve the system; real-time priority was left out for that reason. |

### Phase 4: scan-out window steering (head-tracked modes)

For the head-tracked desktop (`PanController`, `eyepiece_pc.py:1049-1108`) and the 360 player, head motion today goes through the whole PC round trip (~60-100 ms). The display controller can do the panning at scan-out time instead.

**Base mechanism**
- The PC sends a frame larger than the panel, e.g. 2560x1440, tagged with the yaw/pitch it was made for.
- On every refresh, the receiver pushes a **clone of the frame descriptor**. The clone says 1920x1080 with stride 2560, and shifted plane offsets: luma `y*2560 + x`, chroma `1440*2560 + (y/2)*2560 + x`.
- `x, y` come from the newest MCU attitude (`headtrack.c`, 100 Hz) minus the frame's tag.
- The display never sees a frame larger than the panel.
- Margin: 320 px horizontally and 180 px vertically. That is about +-7.3-8.4 deg / +-4.1-4.7 deg, at 38 px/deg (the `PanController` default) to 44 px/deg (1920 px over the 44 deg field of view).

Why it looks possible:
- The frame descriptor has a per-plane table: stride / offset / height / size at `0x40/0x44/0x4c/0x50` for plane 0, and at `0x5c/0x60/0x68/0x6c` for plane 1. The plane count is at `0xb0` (`hwdec.c:33-46, 302-309`).
- `+0x60` is the UV offset, so the unknown `+0x44` is very likely the luma offset.

The idea of shifting the raster by head motion is old: US Navy patent US 4,487,584 (1984, expired) shifted a CRT raster from a head tracker at vertical retrace, using the last sample. What this design adds for a modern panel:

1. **Predict to the moment of light, not to the last sample.**
   - The panel lights rows over ~9.7 ms after the latch.
   - The receiver extrapolates yaw/pitch linearly from the MCU rate to `latch + 4.9 ms` (mid-panel).
   - So a steady head turn is placed where the eye is at that moment, not where it was at the last IMU sample.
2. **Frequency split between goggles and PC.**
   - The goggles handle fast, small yaw/pitch changes inside the margin.
   - The PC keeps handling large and slow motion and all roll, as it does today (PanController, 360 renderer). So the window offset stays near the centre and the margin is rarely used up.
   - When it is used up, the offset clamps softly at the edge until the next frame from the PC re-centres it.
3. **A margin that costs almost no bits.**
   - The margin is on screen only during fast head motion, when the eye's own motion blur hides detail.
   - The encoder gets a QP offset map (NVENC/AMF/QSV ROI or emphasis maps, phase 2 SDKs) with a much higher QP outside the central 1920x1080.
   - Estimate: +10-20 % bitrate instead of the +78 % of the larger area.
   - The decoder size stays fixed (reopening the decoder crashes, `eyepiece_bridge.c:333-336`).
4. **Pre-shear for the rolling scan.**
   - The panel lights top to bottom over ~9.7 ms, so a turning head sees vertical lines lean.
   - The PC knows the angular rate from the pose stream. It renders the frame with a matching horizontal shear (`rate x 9.7 ms` from the top row to the bottom row).
   - This is a plain linear shear when the PC renders the frame; nothing on the goggles.

Everything on the goggles is integer offsets into a buffer and plain yaw/pitch angles: no quaternion difference, no homography, no distortion LUT, no per-slice warp (see section 5).

Unknown, to settle by static analysis first (no unknown commands to the goggles):

- the address alignment the display needs for the offset. Vertical steps are fine (the stride is 256-aligned). Horizontally, 1-16 px steps are usable and 64-256 px steps are not;
- whether the same buffer can be pushed again with another descriptor (`held[]` is keyed by buffer pointer, `dispout.c:126-146`);
- how `libduml_hal` turns `push_frame` into the kernel call, and the kernel's `lcdc_check_frameinfo_v2`;
- decoder limits at 1440p: 12 frames x ~5.6 MB ION, and the waiting screen forces 1920x1080 first (`eyepiece_bridge.c:436`);
- the age of the MCU attitude when it reaches the bridge;
- offsets must stay inside the buffer, or the display reads garbage or faults.

Estimate: head turn -> light ~5-15 ms, plus the (unknown) age of the MCU attitude at the bridge. That is at most one latch wait and the scan, and the prediction to mid-panel removes most of that for a steady turn. It is independent of the PC path.

**Implemented: patch 0005**

| Part | What it does |
|---|---|
| `-X STEP` | the window start moves in horizontal steps of STEP pixels, the step the display accepts (e.g. 16) |
| `-Y` | re-pushes the current picture with a newer window |
| `EP_VIEW` | the pose the picture was made for |
| Safety | the decoder's own descriptor is never changed: the display gets a copy, and every window is clamped inside the decoded buffer |

On the PC:
- the helper's `--pan PPD --margin WxH` crops a larger picture and writes the pose as SGLV records;
- the sender sends them as EP_VIEW, with `--window-margin`.
- Pre-shear is the helper's `--pan-shear-ms`, but the sender does not pass it yet.
- The QP map (item 3) is not done: the margin is encoded at the normal quality, so it costs the full extra area.

Simulated (100 Hz pose sweep at 44 px/deg; pose error at mid-panel, rms; fake HAL, not a device measurement):

| Case | Steered | Unsteered |
|---|---|---|
| 100 fps | 0.05 deg | 0.49 deg |
| 100 fps, view tag 80 ms old | 0.22 deg | 2.29 deg |
| 30 fps, with `-Y` | 0.03 deg | - |
| 30 fps, without `-Y` | 0.35 deg | 0.81 deg |

The unknowns listed above are still unknown. The simulator only checks the descriptors the way a careful driver would (NV12, stride, both planes inside the buffer, luma start alignment).

### Not recommended now

- **Transport change** (F9): ~2 ms, for a USB re-configuration that ends the session.
- **Slices / beam racing**: the project needs one slice per frame, and the HAL decodes whole frames; at most 3-6 ms.
- **Variable refresh (`-Q` qsync)**: the panel would follow the PC's frame timing, which is close to the claims in section 5. It is also risky on its own:
  - every stop path kills the receiver with SIGKILL (`deploy_goggles3.py:714, 739, 1286`; `natartos_watchdog.sh:196`), so `dispout_qsync_off` never runs and the panel could stay in VRR mode;
  - `on_crash` calls into the HAL from a signal handler (`eyepiece_bridge.c:576-581`), which is not async-signal-safe.

## 5. Patents we designed around

Independent claims as published (Google Patents, read 2026-12-04). Status "Active" unless noted. This is an engineering reading, not legal advice; have it checked before relying on it.

| Patent | What the independent claims require (short) | Phases 3-4 |
|---|---|---|
| US 10,974,142 B1 (Sony) | client analyses its timing as frames arrive, to **adjust relative timing** between server VSYNC (or server frame generation) and client VSYNC | nothing is adjusted; the client's timing data is only statistics (phase 0) |
| US 11,517,817 B2 (Sony) | **adjusting the client VSYNC to synchronize it** to the server VSYNC | the panel keeps stock timing; no VRR |
| US 12,390,723 B2 (Sony) | **synchronizing the client VSYNC frequency** to the server's, server frame timing based on its VSYNC | no frequency matching; the source rate is unrelated to the panel (any rate, typically 2x or more) |
| US 11,235,235 B2 (Sony, expires 2040-02-23) | signals sent between devices are analysed and **used to adjust relative timing between their VSYNC signals** | credits carry no time and never move capture/encode timing |
| US 11,801,442 B2 (Sony) | same, between peer devices in multiplayer | not applicable |
| US 11,998,840 B2 (Sony) | **aligning** server and client VSYNC, then scheduling the display time from **server timing information** | no alignment; display ignores PC times (`EYEPIECE_DISP_TS=zero/now`) |
| US 10,102,666 B2 (Google) | head rotation as **quaternions** (predicted vs measured), a **homography** rotation applied to a **distortion LUT**; or per-**slice** homography with forward-integrated IMU samples | integer scan-out offsets from yaw/pitch angles; no quaternion, homography, LUT or slice warp |
| US 4,487,584 (US Navy, 1984) | raster shifting from a head tracker | **expired**; phase 4 builds on it |

Phases 0-2 are ordinary engineering (measurement, framing, GPU paths, native encoders) and do not touch these claims.

What the code does about these claims:
- **`-W` (patch 0002) predicts the next refresh from the display's own pops on the goggles.** It holds a frame on the goggles until shortly before that refresh. It never changes the panel's timing, and it sends nothing to the PC that changes the PC's timing.
- **EP_CREDIT carries counts only** (consumed, window, skipped).
- **EP_LATCH is statistics only**, used for the stats line.

## 6. Latency budget (estimates except where marked)

Present -> light at mid-panel, NVENC:

| | p50 | p95 |
|---|---|---|
| Today (100 fps) | ~54 (43.0 **measured** to push) | ~67 (51.7 **measured** to push) |
| After phase 1 | ~35-40 | ~45-50 |
| After phase 2 (100 fps) | ~23-28 | ~33-40 |
| After phase 3 (source 240 fps) | ~19-24 | ~29-36 |
| If the unexplained 8-13 ms in A stays | add 8-13 to phases 2-3 | |
| goggles-bridge, Goggles 2, camera (display-to-display) | 12.1 **measured** | 16.0 **measured** |

Phase 3's gain on this "present -> light" line is modest. Its real gains are:
- a shorter stick -> present in the sim (source rate instead of panel rate);
- no 10 ms cliffs.

Head-tracked modes after phase 4: head turn -> light ~5-15 ms, whatever the PC path does.

On the one PC measured so far, phase 2 took 43 ms p50 off A (section 0.2). That is more than the 10-20 ms estimated here. On that PC, the default path also could not keep the 100 fps it asks for on a 4K screen (47-51 pictures/s sent).

## 7. Open questions for a device run

Every step in this list is opt-in. The safe order is in the patch README's "Try it on goggles" section.

1. Push -> latch at 100 fps over 10 min (F3): with EP_LATCH (patched bridge without options, sender `--latch`), or with `-M`.
2. `-W 2000`: does capture -> latch drop as in the simulator, and does the real display FIFO behave like the model?
3. `--capture native --pacing 3`: real B and decode times, NEEDKEY -> IDR, and whether the HAL takes non-reference pictures (and skipping them) as the standard says.
4. Whether the panel or the DSI2DSI bridge adds a frame of buffering (camera).
5. `tools/adbhost/bench.py`: through the adb server against the own host. Then decide whether to wire the own host in.
6. Phase 4 (`-X`): offset alignment and re-pushing one buffer. Do the static analysis first; on goggles, only with the head-tracked desktop, and stop at the first wrong picture.
7. Bytes per AU and the encoder's time base in FLV mode on the PC that measured the t2-a FLV numbers (F2 is settled on the test PC only).

## Sources

- goggles-bridge, `docs/LATENCY.md`, `docs/PROTOCOL.md`, `docs/VIRTUAL-DISPLAY.md`: https://github.com/Ammaar-Alam/goggles-bridge
- Patents (claims read on Google Patents):
  - https://patents.google.com/patent/US10974142B1/en
  - https://patents.google.com/patent/US11517817B2/en
  - https://patents.google.com/patent/US12390723B2/en
  - https://patents.google.com/patent/US11235235B2/en
  - https://patents.google.com/patent/US11801442B2/en
  - https://patents.google.com/patent/US11998840B2/en
  - https://patents.google.com/patent/US10102666B2/en
  - https://patents.google.com/patent/US4487584A/en
- FFmpeg 8.1.1, `ffmpeg -h filter=scale_d3d11` (options `width`, `height`, `format`).
- H.264 (ITU-T H.264), 7.4.2.1.1: picture order count type 2 and non-reference pictures.
