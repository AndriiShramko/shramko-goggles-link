# Train 1.6.1 — lead handoff (lead 28, 05.12 ~15:30)

Check state first: `bash C:/dev/ggl-wt/lead-tools/lead_start.sh`, then `git -C C:/dev/ggl-wt/train-161 log --oneline -8`,
the Status of each lane file here, `gh pr list -R AndriiShramko/shramko-goggles-link --state open`.
Lead 28's folder (briefs, findings, build/run logs): `C:/dev/ggl-wt/review-28/`. Lead 27's: `C:/dev/ggl-wt/review-27/`.

## Done (lead 28, 05.12)
- `u161-ux` S2 merged (`4d029f1`): review + adversary r1 HOLD (M1/A2 Goggles 2 consent bypass by bar Start, A1 press
  turning into the opposite action, A3, m1-m6) -> fixed; r2 HOLD (B1 guard disabled a shown Stop — lead's brief rule
  was wrong) -> lead fix `402be86` (guard only delays a Start; monotonic clock) with the r2 adversary tests.
- `u161-f1` merged (`aac9a16`): stage B + fixes (honest 5-s check bound to its session; F1 restart once) + stage C:
  the encoder is warmed with the session's exact settings BEFORE any USB open (leading cause of the owner's Integra
  first-start miss, ~50 %, not proven: cold FFmpeg after the goggles acked simulator mode —
  `review-27/f1/stage-a.md` "По журналам Андрея"); fallback 100 -> 60 fps -> 16 Mbit/s with one same-settings retry
  (P-20 GTX 970); `settle` removed; `restart` test-only. Review r2 SHIP, 5 minors fixed (`5ba8ab2..dccf1e0`).
- Adversary sweep tests updated to S1's rule (`79ec78a`, `95d89eb`); f1 r2 tests skip without goggles-bridge (`bd2a535`).
- Version 1.6.1 (`7f71bc4`). Gates on `7f71bc4`: all pass except 10 upstream-less tests (fixed in `bd2a535`).
- Candidate built: `U:/Temp/goggles-video/train-161/build-bd2a535/ShramkoGogglesLink-Setup-1.6.1.exe`, SHA-256
  `7b6c1bc46c0d31e5dacd73a909e259507a3216cf0b78b5ac120d0cbc063a6e79`, 63,905,425 bytes, selfcheck PASS
  (`review-28/build161-bd2a535/summary.txt`); also on the hub `~/goggles-candidates/1.6.1-bd2a535/` for the laptop.
- main: PR #64 (mj-hwp, Mac SCK sender base + our 2 minor fixes) merged `8a0c620`. #165 merged.
- GitHub answered: #153 #154 #11 #14 #27 #32 #159 #160 #64; D#113 table filled. Hub `pulled.txt` owner fixed.

## Running when written
- G8 A-UX live on Goggles 3 of the candidate (agent; brief `review-28/brief-g8-161.md`; report -> `g8.md` here).
- `u161-i18n` fix round 1 (review HOLD: major 1 = a translated text compared in `_switch_to_360` starts web360 in
  pl/ru/uk; major 2 ruff) — findings `review-28/u161-i18n-r1.md`.

## Next, in order
1. G8 result -> if PASS: board row "A/B можно" + ONE request to the owner (laptop + Integra, steps 1-6 of stage-a
   "По журналам Андрея", prewarm off vs on; the laptop session has the candidate row on the board; it had not picked
   up the 13:30/13:55 rows by 15:25 — the request must make the laptop chat run the board rows).
2. `u161-i18n`: fixes -> r2 check of majors -> merge into train-161.
3. `u161-quality` stage B from train-161 after the i18n merge (spec: 00-plan.md row + `review-28/quality/stage-a.md` §4, §7);
   review + goggles adversary (manual values reach the senders).
4. #12 parts (`C:/dev/ggl-intake` `intake/pr-12-parts` `0ec17e3`, all gates PASS): live G8 on the libusb0 driver (7
   checks in `review-27/intake/adv-macbase.md`) -> our PR co-authored JF-Belanger -> merge.
5. TN000 #159: if no push from him, our commits for the 3 adversary minors on his branch (told him in the PR), live G8.
6. Mac candidate from main (+ #153 signing fix in `m-a-build-ci`: ad-hoc re-sign before zip, CI `codesign --verify
   --strict` on every framework; page: quarantine workaround) -> testers (#153 #154 #10).
7. Release 1.6.1 (`/goggles` references/release.md): train absorbs main (#64), gates, build, G8 incl. path from zero
   (owner power-cycles Goggles 3), site: Integra supported; replies; credits line for mj-hwp.
8. Next train: `u162-res` (00-plan.md row), N3, line E (`community.json`).
