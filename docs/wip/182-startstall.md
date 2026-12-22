# Lane 182-startstall: the stall at stream start (B-048, for 1.8.2)

Branch `lane/182-startstall` from `9dba3082` (1.8.1). Evidence: bench report `U:/Temp/goggles-video/182/b006-ab.md`
(19.12.2026, 9 runs, Goggles 3, Liftoff, capture 60 fps, 30/50/60 Mbit/s), per run `lp/sends.csv`, `lp/frames.csv`,
`lp/pongs.csv`, `lines.txt`, and the PC log `kit/short/run-*.log` in the rig folder.

## Status

- [x] Worktree, receiver queue and sender start read
- [x] Timeline of all 9 runs from the logs (below)
- [x] Cause named with log lines and file:line
- [x] Fix (sender, h264_nvenc only) + test that fails on 9dba3082
- [x] Targeted tests + ruff
- [ ] Live run on Goggles 3 (lead): see "What a live run must confirm"

## Cause

The receiver opens DJI's decoder lazily, on its decode thread, when the first key picture arrives. The open blocks
that thread for 0.36-2.79 s. Its 16-entry decode queue overflows meanwhile, and each overflow makes it wait for the
next key picture, which is up to 1 s away.

Receiver: natartos `f51ba1d`, `mods/eyepiece/bridge/eyepiece_bridge.c` (the `dist/eyepiece_bridge` that 1.8.1 deploys):
- `:247` `#define QCAP 16`: the decode queue.
- `:260-279` `q_push`: a picture before a key is dropped while `g_need_key`. A key with more than one queued entry
  empties the queue (`:266`). When the queue is full (`:267`), it is emptied, the new picture is dropped,
  `g_need_key = 1` is set and the line `decode queue overflow → waiting for next keyframe` is logged (`:272`).
- `:347-353` `decode_thread`: `if (!hw) { if (!a.key) ...; hw = hwdec_open(...) }`. The first PC key picture opens
  the VC8000D on the decode thread.
- `hwdec.c:248-335` `hwdec_open`: ION allocations (8 x 1 MiB streams, 12 x 3.3 MB frames), vdec start and
  `dispout_open` (`vop 0 plane 4 acquired`).
- In this deploy the decoder is not opened earlier. The waiting screen goes through the decoder only when the overlay
  hides the GUI (`show_waiting`, `g_gui_hidden`), and the log shows the open only after the overflows:

```
[goggles] client connected
[goggles] stream: 1920x1080 H264 @60 fps
[goggles] head tracking on requested
[goggles] decode queue overflow → waiting for next keyframe
[goggles] decode queue overflow → waiting for next keyframe
[goggles] dispout: vop 0 plane 4 acquired
[goggles] hwdec: VC8000D H264 1920x1080 ready (stride 2048, 12×3346432 B frames, 8×1 MiB streams, ...)
[goggles] hwdec: first frame fmt=2 1920x1080 stride=2048 uvoff=2211840 pts=1026945557988
```
(r1, `rig/2026-12-19/Goggles3-…/174826/kit/short/run-20261219-174913.log` lines 76-85)

Model: the open takes D. Frame 0 is being opened, so frames 1-16 fill the queue by about 267 ms, and frame 17
(283 ms) overflows. Everything up to key 60 (about 1 s) is dropped. Key 60 is queued, frame 76 (about 1267 ms)
overflows again if D is still running, then key 120, and so on. So there is 1 overflow (59 dropped) for D in
0.28-1.27 s, 2 (119) for 1.27-2.27 s and 3 (179) above that. All 9 runs match. After the decoder is open, the
picture waits for the next 1 s key picture.

## Timeline of every run (sender t=0 = first sent picture; goggles times through pongs.csv)

| run | first key received | frame 0 shown (D) | dropped by then | next shown | stall | dropped | overflow lines |
|---|---|---|---|---|---|---|---|
| r1-auto | 6.9 ms | 1661.7 ms (1655) | 99 | key #120 (sent 2030) at 2063.7 | 402.0 | 119 | 2 |
| r2-50 | 3.8 | 1631.0 (1627) | 100 | key #120 (1966) at 1983.5 | 352.5 | 119 | 2 |
| r3-60 | 14.3 | 1548.8 (1535) | 87 | key #120 (2097) at 2112.4 | 563.6 | 119 | 2 |
| r4-50 | 12.9 | 378.7 (366) | 25 | key #60 (950) at 967.1 | 588.5 | 59 | 1 |
| r5-60 | 14.3 | 402.1 (388) | 25 | key #60 (969) at 985.1 | 583.0 | 59 | 1 |
| r6-auto | 11.5 | 2801.5 (2790) | 169 | key #180 (2993) at 3013.0 | 211.6 | 179 | 3 |
| r7-60 | 7.7 | 800.7 (793) | 50 | key #60 (969) at 988.6 | 188.0 | 59 | 1 |
| r8-auto | 18.9 | 782.6 (764) | 44 | key #60 (994) at 1008.6 | 226.0 | 59 | 1 |
| r9-50 | 12.0 | 374.2 (362) | 20 | key #60 (974) at 991.2 | 617.0 | 59 | 1 |

r1 in detail: t=0 key #0 (101,704 B) sent and received at 6.9 ms, then submitted after the open. `decode_us`
79,456 is only submit to callback, so the open took about 1.58 s. Frames #1-#119 were dropped (2 overflows,
keys #60 at 982 ms and #120 at 2030 ms). Frame 0 was shown at 1661.7 ms (`dropped` 99). Key #120 was shown at
2063.7 ms, so the picture stood still for 402 ms. After that: `queue_depth` 0, `dropped` stays 119 to the end.

Correction to the report: "first picture 1.6 s after the first sent frame at every bitrate" holds only for r1-r3
(1.55-1.66 s). r4, r5, r7, r8 and r9 showed it after 0.37-0.80 s, and r6 after 2.80 s. The time to a moving picture
was 0.97-3.01 s.

## Sender in the first 2 s (all runs): not the cause

- **Backlog:** none. `pts - t_read` is 0.2-0.6 ms from the first picture on (sends.csv), and picture #0 is the first
  capture sent.
- **Pictures before the first key:** none sent. sends.csv `i=0` is `key=1` in every run. The ffmpeg line forces an IDR at
  n=0, and `before_first_key_dropped` (`eyepiece_pc.py` send loop, `state['await_key']`) drops only pictures before it.
- **Burst after the first key:** none. 116-123 pictures in the first 2 s (60 fps capture). The smallest gap is 1.2-1.9 ms
  (the 2 ms + 32 ms capture pairs of a 30 fps game) and the largest is 35-120 ms.
- **Pacing:** the capture rate. The receiver got the first key in 4-19 ms. Its queue fills at the capture rate
  because the decode thread is blocked, not because of a burst.

## Candidates

- Sender drops stale pictures and sends a fresh key once the receiver is ready: the default ffmpeg path
  (ddagrab + h264_nvenc) has no key on request (`KeyRequests` is native-only, `eyepiece_pc.py` session). Holding
  pictures back until the first `EP_FRAME` would only wait for the next 1 s key, so the stall would stay the same.
- Pacing of the first burst: there is no burst (above).
- A receiver queue that drops the oldest: dropping a P picture breaks the reference chain, and DJI's decoder goes on
  from a broken state without an error (see the comment at `GOGGLES_NEED_KEY_LINES`). It does not shorten D either.
- **Chosen (sender, encoder line):** while the decoder opens, a key picture arrives every 15 pictures. A key picture
  empties the receiver's queue (`:266`) before it reaches 16, so it never overflows. When the open ends, the decoder
  goes on from a key picture at most 15 pictures old (at most 250 ms at 60 fps). It catches up the rest of the queue
  in a few ms per picture instead of waiting for the next 1 s key. Goggles 2 uses the same form
  (`bridge_goggles2.keyframe_expr`, start IDRs).
- The root fix on the goggles is to open the decoder at bridge start or on `EP_STREAM`, so D overlaps the PC's
  encoder start. That needs a natartos patch `0002`, a new `dist/eyepiece_bridge` (today byte-equal to v1.6.7) and
  a live check of acquiring VOP plane 4 while the GUI shows the waiting text. It is not done here: no goggles in this
  lane.

## Fix

`eyepiece-pc/eyepiece_pc.py`: `RECEIVER_QUEUE = 16`, `START_KEY_EVERY = 15`, `START_KEYS_S = 5`,
`key_frames_expr(fps, period, start_keys)`. Only for h264_nvenc, `-force_key_frames` becomes
`expr:not(mod(n,P))+lt(n,5*fps)*not(mod(n,15))`, the same form as the old Goggles 2 line
`expr:not(mod(n,300))+lt(n,300)*not(mod(n,10))`. After 5 s the GOP is unchanged, and the bench window starts at
first picture + 5 s. `-g` and `-forced-idr 1` are unchanged, so forced keys are real IDRs.

- AMF, QSV, libx264 and videotoolbox are unchanged. `tests/test_u164_vbv_fix.py` pins AMF and videotoolbox byte for
  byte to 7a8552b. Extend after a live NVENC check.
- Cost: more key pictures in the first 5 s, about 4/s at 60 fps and 6.7/s at 100 fps. CBR then gives the P pictures
  about 14% fewer bits at 30 Mbit/s 60 fps (at 100 fps about 35% fewer) for those 5 s. A key picture of about 245-300 KB
  is far under the 1 MiB cap.
- An open longer than 5 s falls back to the old behaviour (an overflow, then the next 1 s key).

Test: `tests/test_182_startstall.py`. A model of `q_push` and the decode thread, fed by the real nvenc ffmpeg line,
with the 9 measured open times.
- It reproduces the bench drops (59/119/179) with one key a second.
- With the fix there are 0 overflows and no stand-still after the first picture, at 60 and 100 fps.
- The GOP after 5 s is unchanged, and a short GOP (0.1 s) gets no extra keys.
- `tests/test_u164q_keyframe_vbv.py` `_gop` now reads only the GOP term of the expression.

## What a live run must confirm

The same rig kit (`goggles_rig.py run`, `--latprobe`), 60 fps, Auto and 60 Mbit/s, about 3 runs each:
- `lines.txt` has no `decode queue overflow`.
- frames.csv: `dropped` at the start is small. It counts only the queue entries emptied by the start keys, not
  59/119/179. The second shown picture follows frame 0 within one or two refreshes and is a key picture sent at
  most 15 pictures before frame 0 was shown.
- The start freeze (first picture to the next one) is under 200 ms in every run. The time to a moving picture is
  about D (0.4-2.8 s on the bench), not D + up to 1 s.
- Keys/s and sharpness inside the window (from first picture + 5 s) match the 1.8.1 bench.
- D itself: frames.csv row 1 `t_shown - t_recv`. If D is often over 5 s, raise `START_KEYS_S` or do the receiver
  fix.

Not verified here: anything on the goggles. No live run, no ffmpeg (the GPU was busy). That nvenc encodes the forced
IDRs every 15 pictures at the start with `-forced-idr 1` is the same mechanism as the 1 s keys and the Goggles 2
start IDRs, but it was not encoded in this lane.

## Cost notes

- Most turns: finding the receiver source (`C:/dev/_upstream/natartos` at the f51ba1d pin; not in the repo, only in
  `goggles-mods/build.sh` `UPSTREAM`) and building the per-run timeline. One script over all 9 runs (`tl.py` in the
  scratchpad) did it in one step. It would have been cheaper if the agent map named the upstream path of the receiver
  source and the bench folder had a start timeline per run.
