# Lane t4-c: rework of PR #73 (experimental Goggles 2 path through goggles-bridge), status

The plan of this lane is `docs/wip/train-plan/t4-c-bridge-pr73.md` on branch `train-2`. This file is the working
status of the branch `intake/pr-73`; the lead removes it before the merge into `main`.

Sync ref (PR head `79fb84a` merged with `origin/main` `d6a67c0`): `ccbed7c`. Negative controls use it as `--ref`.

## Status

- [x] D11 to D19 confirmed by the lead (2026-12-03). N1 (heartbeat before the identity request) is NOT accepted:
  stage S7 does not run unless the lead says so.
- [x] S0 branch and sync: sync ref `ccbed7c`; the three commits of the author keep author and hashes
  (`ecea7ca`, `16cccc9`, `79fb84a`); `tests/test_bridge_goggles2.py` 24 passed, 4 skipped (needs_upstream)
- [ ] S1 whole-packet guard and frame guard, NEG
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

(none yet)

## Cost notes

- S0 (lead): one merge without conflicts and one pytest run.
