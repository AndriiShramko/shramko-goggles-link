# p131 integration gates

## Status

- [x] merged c-x264 (115db72), b-buttons (434b6a8), d-update-notice (bc79d1b), a-one-copy (8630675), --no-ff, no conflicts
- [x] tests of all merged lanes' own files plus the other test files changed since main (41 files): 538 passed, 1 skipped, 1 failed (339 s)
- [x] the one failure: tests/test_start_notice.py::test_no_banned_phrases[README.md] (lane d's test against lane b's README line: "1.2.0/1.3.0 users: presses ... may" matched FUTURE_DATE). Fixed in README.md by rewording to "If you used 1.2.0 or 1.3.0, ... could have changed"; test_start_notice + test_notices: 19 passed
- [x] lane a tests again (test_instance_guard, test_launcher_131) plus test_bridge_back: re-run after merge, see commit
- Not run: G2/G3/G5/G6, full tests/ directory (lead's gates), no goggles, no launcher.

## Train gates (train 1.3.1, `python -X utf8 scripts/gates.py --base main`, log `C:/dev/ggl-wt/review-131/gates-train-G1-G6.log`)

- [x] G1 PASS: duml self-check OK; enable packet 550e04662a1b112740076401349d
- [x] G2 PASS (rc 0, 3.7 s): PASS no B-frames
- [x] G3 PASS (rc 0, 228.9 s): simulation window_closed: PC side ok, goggles side ok -> PASS
- [x] G4 PASS (rc 0, 308.1 s): 539 passed, 1 skipped
- [x] G5 PASS (rc 0): All checks passed!
- [x] G6 PASS (rc 0): scan_injection: 0 hard, 5 notice
- [x] LINKS PASS: 0 missing relative link(s); gates: 7 run, 0 failed
- [ ] G7 build (SHRAMKO_ADB_DIR=C:/dev/_tools/platform-tools, ffmpeg from 1.2.0 at C:/dev/_tools/ffmpeg-1.2.0/ffmpeg.exe, SHA-256 ed8f66cb877087a96f5bbb40a2944f0e764f2ad8870d5cb647360d912e62bc07, 110590976 bytes), then --selfcheck

## Cost notes

- Integrator p131 (~8 turns): most time went to the 6-minute test run; cheaper would be running only the lanes' own files (not every test changed since main) and testing README banned phrases across lanes before merge.
