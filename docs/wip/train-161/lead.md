# Train 1.6.1 — lead handoff (lead 27 → lead 28, 05.12 ~16:00)

Check state first: `bash C:/dev/ggl-wt/lead-tools/lead_start.sh` (pulls program reports too), then
`git -C C:/dev/ggl-wt/train-161 log --oneline -8`, the Status of each lane file here, and
`gh pr list -R AndriiShramko/shramko-goggles-link --state open`. Lead 27's folder: `C:/dev/ggl-wt/review-27/`.

## Done (lead 27, 05.12)
- Site 0.6.9 live (Goggles page texts in 4 languages, review SHIP, verify-live PASS); site main `ec9f5d2` pushed.
- Merged into main: TN000 #158; jonkers71 #157 #156 #151 #129; devilcg #147 #144 #143 #148 (our intake commits on
  his branches); ours #108 #114 #115 #162 (CI flake) #164. #165 (CONTRIBUTORS + Community snapshot) auto-merge after CI
  by a background job — check `gh pr view 165 --json state`; if open and green: `gh pr merge 165 --merge --admin`.
- Replies posted to every open PR (decisions in vault journal «люди GitHub» 05.12 and `review-27/intake/backlog.md`).
- train-161 = main (devilcg etc.) + plans + u161-ux S1 (merged `e9447d5`).

## Running when lead 27 stopped (agents of lead 27's chat; they write files, nobody needs to wake them)
- `u161-ux` S2 — DONE 05.12 ~16:30 (5 commits b6a67a8..8aa890c, all 10 items; tests 17+10+4 new, NEG; GUI 522 passed; G1 G2 G5 G6 LINKS pass, G3 not re-run after the last 2 small edits, G4 not run; 25 screenshots `U:/Temp/goggles-video/ux-s2/shots/`; one line added to `packaging/ShramkoGogglesLink-Setup.spec` (`gui.texts` hidden import); requests (a) 'not answering' → `texts.SWITCH_ON_HINT` step and (b) `code: goggles2_needs_consent` on the refusal → for u161-f1 in `gui/stream.py`). NEXT: review + goggles adversary on `train-161...u161-ux` (S2 is large: review and adversary as two agents), fixes, merge; then f1 does requests (a)(b). Was: (worktree `C:/dev/ggl-wt/u161-ux`): bar Start/Stop + Report + Build it with us on every screen, Quality,
  visible-disabled settings, texts, before-Start steps, feedback model, Goggles 2 refusal handling, screenshots
  (`U:/Temp/goggles-video/ux-s2/`). Spec: `review-27/ux/brief-s2.md` + `review-27/ux/s2-additions.md` (items 6-10).
  It may stop at ~45 replies with an exact Status of what is left: then start the next S2 agent with the same brief.
- `u161-f1` stage B — DONE 05.12 ~16:10 (`abc2125`, `d9c5858`; 20 new tests, NEG 18/20, gates pass except G4 not run; offline PSNR min still desktop 19.8 → 55.3 dB, CPU 2.01 → 1.60 cores; live switches `SHRAMKO_BRIDGE_ENC=new|160|new60`, `SHRAMKO_BRIDGE_F1=off|settle|restart`; requests to u161-ux in its Status). NEXT: review + goggles adversary on `train-161...u161-f1`, then merge. Was: (worktree `C:/dev/ggl-wt/u161-f1`): bridge command wrapper (one-graph ddagrab = perf fix 1,
  keyframe policy), honest status in `gui/stream.py`, F1 candidates behind switches, Goggles 2 consent refusal
  `goggles2_needs_consent` (contract C1 in 00-plan.md). Inputs: `review-27/f1/stage-a.md`, `review-27/perf/stage-a.md`.

## Next, in order
1. When S2 Status says done: one review + goggles adversary (diff `train-161...u161-ux`), fixes, merge into train-161.
   Same for u161-f1 stage B (adversary mandatory: bridge = goggles path).
2. Mac base: `intake/pr-64` in `C:/dev/ggl-intake` (main merged into mj-hwp's #64, adversary CLEAN, 2 minor:
   `--log-frames` line per dropped frame after the dead-man stop at `eyepiece_pc.py:1920-1928`; native path does not
   require a first keyframe `:1206,:1438-1440`) → fix the minors as our commits, push to his branch (we told him we
   would), `gh pr ready 64`, CI, merge; then the Mac candidate (file + SHA-256) to testers (list in
   `review-27/intake/mac-base.md`). #12 parts (`intake/pr-12-parts`, co-authored JF-Belanger): adversary MAJOR — a
   timed-out 0x64 enable write now ends a Windows run with a false "refused" (`goggles_usb.py:205-208, 781-782`,
   launcher `:1340-1345`); decision lead 27: the enable step must keep main's behaviour on a timeout (re-check and
   re-send after 2 s); `review-27/intake/test_adv_macbase_12.py` must pass; then live G8 on the libusb0 driver
   (7 checks in `review-27/intake/adv-macbase.md`) before merge.
3. TN000 #159: waiting for his fixes (3 adversary minors posted); then live G8 Goggles 3 (scenarios in
   `review-27/intake/adv-tn000.md`). #160 after #159. #161 as lanes after his `SHRAMKO_GOGGLES_DIST` fix.
4. `u161-i18n` after S2 merges (`review-27/i18n/plan.md`); newcomer issues per language.
5. Live acceptance A-UX + Integra session with the owner (ONE request, full scenario from `review-27/f1/stage-a.md` §7
   + perf `stage-a.md` §5: Integra on the main PC under the GoPro, Goggles 3 unplugged; his laptop for the hybrid
   check). Then build, G8 Goggles 3, release 1.6.1 (`/goggles` references/release.md), site: Integra not
   experimental; replies to people.
6. GitHub order (README call "Build it with us", D#18 roadmap, D#61 "window done", guide issues incl. window
   translations), line E (`community.json` on update-feed weekly), mail replies to reporters P-16, R-20261202-0003,
   R-20261203-0001 via the laptop (board line).
7. Open questions to people: #155 mulasnet (log + firmware), #80 plisek98 (post-adb PR + C sources), #118 K5ST3N
   (4 points; from 12-06 we add 1 and 3 ourselves), #110 Zeyphers (e-mail link; lane in the train).
