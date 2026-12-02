# p131 integration gates

## Status

- [x] merged c-x264 (115db72), b-buttons (434b6a8), d-update-notice (bc79d1b), a-one-copy (8630675), --no-ff, no conflicts
- [x] tests of all merged lanes' own files plus the other test files changed since main (41 files): 538 passed, 1 skipped, 1 failed (339 s)
- [x] the one failure: tests/test_start_notice.py::test_no_banned_phrases[README.md] (lane d's test against lane b's README line: "1.2.0/1.3.0 users: presses ... may" matched FUTURE_DATE). Fixed in README.md by rewording to "If you used 1.2.0 or 1.3.0, ... could have changed"; test_start_notice + test_notices: 19 passed
- [x] lane a tests again (test_instance_guard, test_launcher_131) plus test_bridge_back: re-run after merge, see commit
- Not run: G2/G3/G5/G6, full tests/ directory (lead's gates), no goggles, no launcher.

## Cost notes

- Integrator p131 (~8 turns): most time went to the 6-minute test run; cheaper would be running only the lanes' own files (not every test changed since main) and testing README banned phrases across lanes before merge.
