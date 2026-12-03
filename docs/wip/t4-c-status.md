# Lane t4-c: rework of PR #73 (experimental Goggles 2 path through goggles-bridge), status

The plan of this lane is `docs/wip/train-plan/t4-c-bridge-pr73.md` on branch `train-2`. This file is the working
status of the branch `intake/pr-73`; the lead removes it before the merge into `main`.

Sync ref (PR head `79fb84a` merged with `origin/main` `d6a67c0`): `ccbed7c`. Negative controls use it as `--ref`.

## Status

- [x] D11 to D19 confirmed by the lead (2026-12-03). N1 (heartbeat before the identity request) is NOT accepted:
  stage S7 does not run unless the lead says so.
- [x] S0 branch and sync: sync ref `ccbed7c`; the three commits of the author keep author and hashes
  (`ecea7ca`, `16cccc9`, `79fb84a`); `tests/test_bridge_goggles2.py` 24 passed, 4 skipped (needs_upstream)
- [x] S1 whole-packet guard and frame guard, NEG: `TEMPLATES`, `STAGE_TEMPLATES`, `parse_packets` (version 1,
  CRC-8, CRC-16), `check_outgoing(data, stage)`, `GuardedTransport(stage=1)` + `open_stage2()`, frame measured
  across writes by the last-fragment flag (video payload byte 2), first oversize frame raises and all later
  writes refused. `tests/test_bridge_guard_stages.py` 12 passed, 1 skipped (needs_upstream); NEG OK on `ccbed7c`
  (12 failed on the old guard); `tests/test_bridge_*.py` 64 passed, 5 skipped; ruff clean.
  Not verified here: simulator-mode flags byte `0x40` (ack 2, as heartbeat and identity) and "byte 2 of the video
  header = 1 on the last packet" (taken from `scripts/simulate_goggles2.py`); the needs_upstream test
  `test_upstream_packets_match_the_templates` checks both against goggles-bridge at the pin, CI only (D18).
- [ ] S2 identity probe in the factory, simulator both ways, NEG
- [ ] S3 one DJI device, checked at every open, NEG
- [ ] S5 loader, manifest, frozen message, NEG
- [ ] S4 launcher side (Assistant, update check, selfcheck, console close, ffmpeg), NEG
- [ ] S6 user texts, docs, licence note
- [ ] Review: reviewer and device-safety adversary SHIP
- [ ] Author's live run of `intake/pr-73` read (lead)
- [ ] S8 merge commit (lead)

Order of stages: S1, S2, S3, S5, S4, S6 (one file, no parallel edits of `orchestrator/bridge_goggles2.py`).

## Requests to other stages or to the lead

- S1 to S2: `GuardedTransport` now starts in stage 1, so until S2 lands the engine's first heartbeat is refused
  (`ForbiddenPacket`) and the bridge path cannot stream; this is intended. S2's probe writes
  `build_packet('identity', seq)` through the stage-1 transport and calls `open_stage2()` only after
  `match_identity`; `transport_factory` must return the transport in stage 2. `scripts/simulate_goggles2.py:211`
  builds `GuardedTransport(goggles.open())` (stage 1): S2 must route it through the probe; its
  `only_allowed()` (line 83) still uses `ALLOWED` (kept, cmd -> name). A hook for S7 (N1): add `'heartbeat'`
  to `STAGE_TEMPLATES[1]` only inside the probe, never in the table for the engine.
- S1 to S6: `Reporter.on_frame_guard` (bridge_goggles2.py) still says "a write ... was not sent" and reads
  `dropped`; the guard now stops the stream at the first oversize frame (event fields `wire_bytes`,
  `frame_bytes`, `limit`, `dropped=1`). Reword the window line; `OVERSIZE_STOP` and `OVERSIZE_WINDOW_S` are gone.

## Cost notes

- S0 (lead): one merge without conflicts and one pytest run.
- S1: most turns went to finding the exact flags byte and the video last-flag without upstream on the PC (adversary
  table row 1a, n3 evidence hex, the simulator); a plan row listing the full template bytes would have saved ~4 turns.
