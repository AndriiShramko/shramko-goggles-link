# Lane release-168 (release 1.6.8): texts and version bump

Worktree C:/dev/ggl-wt/release-168, branch release-168 (wip/168-gui + origin/main), BASE 49e3154. Texts only;
the device code is unchanged since v1.6.7. The lead does gates, build, live check and publishing.

## Status

- [x] 1. Version bump, mirroring the 1.6.7 bump (69b6c0a, ed10df9, a3362ef, de72f03, fec187a):
      `__version__`, README status line + "What 1.6.8 changes", AGENTS.md line 3, llms.txt, README.hu/zh-Hans status
      line, README.pl status line + "Zmiany w wersji 1.6.8". FAQ: the 1.6.7 lines were feature content, left alone.
- [x] 2. docs/releases/1.6.8.md (LIVE-168 block says "not run on goggles yet": the lead replaces it after the live check)
- [x] 3. docs/STATUS.md 1.6.8 entry (line 3, N3 line of "In short", section with LIVE-168 block for the lead)
- [x] 4. Site: C:/dev/ggl-wt/site-168 tools/goggles/notes/1.6.7-lacks.json (site-168 commit 6e7308f; en 312,
      pl 305, uk 305, ru 306 characters, limit RELEASE_TEXT_MAX 320)
- [x] 5. Checks: docs tests (13 files from the grep) + version tests (gui_update, gui_brand_links, gui_community)
      + test_gui_168_building: 267 passed, 0 failed (log C:/dev/ggl-wt/review-38/release168-tests.log). Quick gates
      G1,G5,G6,LINKS --base origin/main: 4 run, 0 failed, 2 s (C:/dev/ggl-wt/review-38/gates-quick.log).
- Lane done. Left for the lead: replace the LIVE-168 blocks (docs/releases/1.6.8.md, docs/STATUS.md) after the live
  check; PR #272 still OPEN at the end (not mentioned); PR #275 OPEN on GitHub while its content ships here.

Facts gathered (11.12): PR #272 OPEN (not merged: not mentioned). PR #275 OPEN on GitHub, its content is in this
branch through wip/168-gui. Merges since v1.6.7: #270, #271 (kutsaltotem). CONTRIBUTORS since v1.6.7: EklavyaSehrawat.
Open bugs filed after v1.6.7: #279 (Mac, program 1.2.0), #268 (version unknown). No open issue names a problem
with 1.6.7 itself.

## Cost notes

- release-168 (11.12): most turns went to finding where each 1.6.7 text lived (six bump commits, then reading each
  file's slice to Edit it). Cheaper: a release checklist in docs/agent-map.md naming every file and line a version
  bump touches (version, README status line + section, AGENTS line 3, llms.txt, STATUS line 3 + section, hu/zh/pl).
