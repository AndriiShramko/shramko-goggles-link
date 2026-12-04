# t3 release texts (1.5.0)

Worker file of the release text stage (lead chat 21). Brief: `C:/dev/ggl-wt/review-21/brief21-release-texts.md`. Proof file:
`C:/dev/ggl-wt/review-21/rel21-claims.md`.

## Status

- [x] 1. `__version__` 1.5.0; release notes `docs/releases/1.5.0.md` (markers: installer, G8, feedback live, web360 latency)
- [x] 2. `docs/STATUS.md` (header, In short, "What 1.5.0 changes", "Not verified")
- [x] 3. `README.md` (status line, sections for `--web360`, report, new checks)
- [x] 4. `docs/FAQ.md`, `CONTRIBUTORS.md` ("In the 1.5.0 release")
- [x] 5. checks: ruff, 117 tests, LINKS gate; claims file written
- [ ] lead: replace the markers (`installer`, `G8`, `web360 live`, `web360 latency`, `feedback live`, `release date`) after the live series

## Not verified

- Nothing here was run on goggles. Live reports are those of earlier code (360 runs `db77e2d`, latency `4d855d4`, `3a78bd3`).
- README and FAQ cannot hold a number in ms (`tests/test_start_notice.py` LATENCY_NUMBER); the numbers are in STATUS and the release notes only.
- README line "low latency" in "What it does" was already there; not touched.

## Cost notes

- Most turns went to finding where each lane's user-visible facts live (statuses are 300+ lines of test counts). Cheaper: each lane file with a 5-line "What the user sees" block.
