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
- [x] S2 identity probe in the factory, simulator both ways, NEG: `IdentityRefused`, `incoming_packets`,
  `match_identity(reply, seq)` (D11), `probe_identity(inner, seq)` (one identity write through the stage-1
  transport, reads up to 1.5 s in 500 ms reads), `control_opener`, `transport_factory(..., open_inner=)` (counter
  in the closure, cap 3 across reconnects, another model stops at once, inner closed on every failed probe,
  stage 2 only after an exact match; once refused every later call refuses without opening), `run_probe` and
  `--bridge-probe` (`PROBE_FLAG`, `BRIDGE_FLAGS`, `parse_options()['probe']`), `run_bridge`: `transport` is now
  a dll -> fake inner link routed through guard and probe, refusal sets `stop_event` and is raised even if the
  engine swallows it, guard events reach the Reporter as a row (the PR passed `reporter` where
  `on_event(event, **fields)` is called: a TypeError on `frame_guard`). Simulator: own DUML decode/replies
  (no goggles-bridge import in `FakeLink`), `cold_identity` / `--no-cold-identity`, scene `no_cold_identity`,
  `wrong_identity` now expects one identity packet only. `tests/test_bridge_probe.py` 31 passed; NEG OK on
  `ccbed7c` (31 failed); `tests/test_bridge_*.py` 95 passed, 5 skipped; ruff clean on the 4 touched files.
  Old test changed: `test_parse_options_checks_values` (dict has `probe`).
  Not verified here: that the real engine does not retry `IdentityRefused` and retries the upstream
  `UsbTransportError` raised from `transport_factory` (no upstream on this PC, D18); the factory refuses every
  later open and `run_bridge` sets `stop_event`, so a retry sends nothing more either way. Simulator scenes
  with the real engine not run (never run as a program).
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

- S2 to S4 (launcher): `shramko_goggles_link.check_argv` must accept `bridge.BRIDGE_FLAGS` (`--bridge-probe`)
  only with `--experimental-bridge` (FLAGS / BRIDGE_PREFIXES 157-167); until then the launcher refuses it as
  an unknown argument. `bridge_path` returns after `run_bridge` with the probe dict as summary (no change needed).
- S2 to S3: `transport_factory` now takes `open_inner=` (default `control_opener(up, bus_name, port, strict)`,
  which keeps the selector); the per-open device check goes into `control_opener` or before `open_inner` in
  `factory`, before the probe write, so a refused device counts no attempt.
- S2 to S6: window texts of the probe: `refused_text`, `no_reply_text`, the two `Identity probe:` lines of
  `run_probe`; the failed-probe retry message reaches `Reporter.on_waiting` as kind 'other' ("The USB link
  ended (no valid identity reply ...)"): reword if wanted.

## Cost notes

- S0 (lead): one merge without conflicts and one pytest run.
- S1: most turns went to finding the exact flags byte and the video last-flag without upstream on the PC (adversary
  table row 1a, n3 evidence hex, the simulator); a plan row listing the full template bytes would have saved ~4 turns.
- S2: few turns; the most went to the NEG first showing a collection error (module constant in a test default arg); writing tests with literals from the start, as the S1 note says, would have saved one round.
