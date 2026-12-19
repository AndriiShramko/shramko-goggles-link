# Lane 181-g2: Goggles 2 path against goggles-bridge (wip/181-g2-bridge, base origin/train-181 95cbdc73)

Rule of 18.12: without our own Goggles 2, invent nothing; take what users confirm works. Source read (never run):
`Ammaar-Alam/goggles-bridge` main `f153064` (0.3.2, 2026-11-30), cloned read-only into `U:/Temp/quarantine/g2-src/goggles-bridge`.
Licence GPL-3.0 (LICENSE), the same as ours; already in `THIRD_PARTY.md` and carried unmodified (`orchestrator/goggles_bridge.sha256`).
Upstream after 0.3.2: only open PR #64 (Intel Quick Sync / CPU fallback, branch `fix/windows-encoder-fallback`), one user report
of it working on an MX350 with ~300 ms delay (#63), the follow-up fix not confirmed. Not taken.

## Step by step: ours (train-181) against goggles-bridge 0.3.2

| Step | goggles-bridge 0.3.2 | Ours before this lane | Same? |
|---|---|---|---|
| USB | DJI driver 5.0.0.7 `libusb0_device.dll` (SHA-256 checked), VID 2CA3 PID 0020, interface 4, EP 0x04 / 0x85, high-speed only, 16 KB writes | the same upstream `usb_transport`, opened by bus name, one device, inside `GuardedTransport` | yes (ours adds guards) |
| Handshake | heartbeat 00/00 every 0.5 s, then identity 00/ff, then simulator mode 0b/1a, then video; 4 s handshake limit; 3 tries | our identity probe first (no heartbeat; live on Goggles 2 fw 01.13 by the PR #73 author, 2026-12-03), then the same upstream session | yes, plus one probe |
| Keep-alive, loss | heartbeats every 0.5 s, session lost after 3 unanswered (#37), reads 500 ms | upstream engine unchanged | yes |
| Reconnect | engine loop, 1 s retry | upstream loop, plus our identity check on every open | yes |
| Encoder test | `check_encoder` 1 frame before every run | prewarm with the session's exact command, 60 fps / 16 Mbps fallback (P-20), spare capture or encoder | ours is a superset |
| Capture default | gfxcapture with NVENC, ddagrab with AMF | **ddagrab for every model** (R2, measured on Integra) | **no** |
| NVENC keyframes | IDR every 3 s and every 0.1 s in the first 3 s, `-g` 300 at 100 fps (#32: fixed the Goggles 2 black screen of #27, confirmed by Reflexcent on a Goggles 2) | **1.6.1 policy for every model**: 3 IDRs in 0.3 s, then one every 30 s, `-g` = fps; buffer at 60 fps 384,000 not 448,000 (checked on Integra only) | **no** |
| Frame size | 56,000 B cap; an oversize frame restarts the encoder, 3 in 5 s stop | upstream unchanged, our guard as backstop | yes |
| FFmpeg | `GOGGLES_FFMPEG` before the bundled one (0.3.1 #54; FFmpeg 8.1 for GTX 10 cards, confirmed in #52 by jvpag and rndmsfree) | **bundled first** in the frozen build | **no** |

User reports (vault registry): P-20, Goggles 2 on a GTX 970 (1.6.0, ddagrab default): "Capture ended" at 100 fps / 32 Mbps,
469 frames at 16.9 fps with 60 / 16. The ddagrab chain downloads every frame to the CPU and scales it there; goggles-bridge's
gfxcapture + NVENC chain keeps it on the GPU. Plausible, not proven (no encoder log of that run).

## Change (Goggles 2 only, identity `E3T ZV900`; Integra and Goggles 3 unchanged)

- `model_mode()`: a ZV900 runs mode `160` = goggles-bridge's encoder command unchanged, unless `SHRAMKO_BRIDGE_ENC` is set.
- `make_settings()`: with `opts['upstream_capture']` (ZV900) the capture is goggles-bridge's own default.
- `prewarm_spares()`: the spare of gfxcapture is ddagrab (the spare of ddagrab stays gfxcapture).
- `find_ffmpeg(model, log)`: `GOGGLES_FFMPEG` before the bundled `ffmpeg.exe` for a Goggles 2 (ZV900) only, and only as
  an absolute path to an existing file (`goggles_ffmpeg_problem`); otherwise it is ignored with one run-log line why
  (`GOGGLES_FFMPEG_IGNORED_LOG`). Integra, Goggles 3 and an unidentified device: the bundled FFmpeg as before; with no
  bundle (dev tree) `GOGGLES_FFMPEG` is no longer read for them (`SHRAMKO_FFMPEG`, PATH, winget unchanged).
- Every real run logs the full path of the FFmpeg it starts (`FFMPEG_USED_LOG`, all models; simulated runs start none,
  so the integra-native byte-for-byte pin of simulated runs is unchanged). Review 39 G2 finding.
- A run-log line `UPSTREAM_AS_IS_LOG` when it applies. On a still screen gfxcapture restarts every 5 s (upstream behaviour);
  the window then says only the first line of `STILL_SCREEN_TEXT` (no "ddagrab (the default)" claim).

No upstream code was copied: the path calls goggles-bridge's own pinned functions, so no CREDITS entry or Co-authored-by.

## Checks

- [x] `tests/test_181_g2_bridge.py`: 6 passed; negative control against origin/train-181: NEG OK (5 failed, the Integra
      guard test passes on both, as it should).
- [x] Bridge, Integra, Goggles 3 hand-over, GUI bridge, deploy tests (40 files): 694 passed, 40 skipped (goggles-bridge not
      fetched in the worktree; the quarantine clone is never imported).
- [x] `scripts/gates.py --only G1,G2,G5,G6,LINKS --base origin/train-181` on 3012f428: 5 run, 0 failed.
- [x] Review 39 G2 fix (`GOGGLES_FFMPEG` scope): `tests/test_181_g2_bridge.py` 13 passed; the 8 new or changed FFmpeg
      tests fail on 7e80e700 (NEG OK, 8 failed). Bridge, Integra, Goggles 3, deploy tests (53 files): 1069 passed,
      38 skipped. Gates G1,G2,G5,G6,LINKS on 9a8c67ef: 5 run, 0 failed.
- Left for the lead: whole suite, a live run on a Goggles 2 by an owner, a window text for old NVIDIA cards that names
  FFmpeg 8.1 and `GOGGLES_FFMPEG` (upstream's hint wording; not added here, texts are pinned by tests).

## Not verified

On a real Goggles 2 (we have none): the picture with gfxcapture + upstream keyframes through our wrapper, the GTX 970 case,
`GOGGLES_FFMPEG` with FFmpeg 8.1 on a GTX 10 card. The 40 skipped tests need the fetched goggles-bridge.

## Cost notes

- 181-g2: most turns went to finding that our path already runs goggles-bridge f153064 and where it edits its command;
  the agent map's bridge row plus a one-line "what we change in upstream's command" list would have saved ~5 turns.
- 181-g2 review 39 fix: 2 turns went to the integra-native pin (simulated run log byte for byte against BASE),
  which a new log line in every run breaks; a map row "run-log pins: tests/test_integra_native.py" would have saved them.
