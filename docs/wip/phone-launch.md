# Phone to goggles launch (lead 38, 11.12.2026): lane status

Branch `wip/phone-launch`, base `bfe05ea`. Rules: `C:/dev/ggl-wt/workflows/prompts/phone-common.md`, stages in
`phone-stages.md`. Hand-over folder `C:/dev/ggl-wt/review-38/phone/`; renders in `U:/Temp/goggles-video/phone/`.

## Status

Stage design:
- [x] `mobile/ui/` prototype: index.html, styles.css, app.js, i18n en/pl/uk/ru, ecosystem.json; test `tests/test_mobile_ui.py`
- [x] `mobile/brand/` SVG masters (generator `mobile/brand/make_brand.py`), PNG renders on U: only
- [x] `mobile/ui/README.md` (how to open, structure, ecosystem.json format, how a native shell wraps it)
- [x] screenshots 390x844 en + ru, audit 0 of 72 pages with faults, contrast none below 4.5, one phrase per image in
  `C:/dev/ggl-wt/review-38/phone/design-report.md`, fixes (cut goggles on two posters, heading spacing)
- Stage design done. Next: plan (docs and issue drafts with the slugs below), site, announce, review, skills.

Stage plan:
- [x] A. New repo `C:/dev/shramko-goggles-link-mobile` commit a85589d: `ui/`, `brand/` moved (paths fixed, SVGs
  regenerated), README (gh-publish), LICENSE, NOTICE, CITATION.cff, AGENTS, AGENT_SETUP, llms.txt, SECURITY,
  docs/warnings.md, docs/plan.md, CONTRIBUTING, CONTRIBUTORS, issue forms, PR template, .gitignore, CI
  `.github/workflows/check.yml` + `tools/check_ui.py` (selftest 7 of 7), `tests/test_ui.py` (moved test)
- [x] A. `mobile/` and `tests/test_mobile_ui.py` removed here (prototype moved to shramko-goggles-link-mobile)
- [x] A. `C:/dev/ggl-wt/review-38/phone/mobile-repo.json` (description 300 chars, 18 topics, labels to copy)
- [x] B. `docs/ecosystem.md`, README line (family list), AGENTS.md and llms.txt pointers; `gates.py --only LINKS`
  0 missing; pytest -k "readme or docs or links or start_notice or llms or agents or ecosystem" 55 passed 1 skipped
- [x] C. Issue drafts `C:/dev/ggl-wt/review-38/phone/issues/` + `index.json`: umbrella + 13 mobile sub-issues,
  2 main sub-issues (`pc-receive-from-phone`, `ecosystem-feed`), `90-main-pointer`; 16 tokens used, all have a draft;
  labels all exist in the main repo; umbrella @mentions 6 (research list)
- Stage plan done. Next: site, announce, review, skills.

Facts for the next stages (plan):
- New slugs beyond the UI list: `test-path-b-iphone`, `android-usb-detect`, `android-integra`, `iphone-broadcast`,
  `pc-receive-from-phone` (main), `main-pointer` (main). `ecosystem-feed` is a MAIN-repo issue.
- Site stage: link the new repo `https://github.com/AndriiShramko/shramko-goggles-link-mobile`, not `tree/main/mobile`
  (recon suggested `mobileDir`); the mobile README's first line links the page `/en/dji-goggles/phone/`.
- Research corrections to decision 4A: Integra/Goggles 2 route has the goggles as USB host and the phone as AOA
  accessory; Android WebView has no WebUSB, so device code is native. Written so in README and docs/plan.md.
- Naming clash: main `docs/ARCHITECTURE.md` "path A" = Integra, "path B" = Goggles 3; the phone docs use A = cable,
  B = through a computer (noted in docs/plan.md).
- Credit claim "Community tab of the program" in mobile texts: the feed is built from the MAIN CONTRIBUTORS.md, so
  mobile contributors appear there only if the lead adds them.

Issue tokens used by the UI (the plan stage writes drafts with these slugs; the lead replaces `ISSUE:<slug>`):
`umbrella`, `test-path-b`, `research-android-usb`, `translate-mobile` (level 20$-chat); `mobile-ui-polish`,
`ecosystem-feed` (agent-100); `android-shell`, `iphone-shell`, `android-capture` (agent-200);
`android-usb-goggles3`, `iphone-usb-research` (pro).

Facts for the next stages:
- PNG files stay on U: (no repo rule seen that allows new PNG; `packaging/icon/` keeps one PNG made by a script).
- The Discord server name "Shramko Team FPV Toolbox" comes from the stage prompt; the repo holds only the invite
  `https://discord.gg/rRDyyAXRv5` (gui/community.py `DISCORD`).
- The Vista relay repo sits under the account `EklavyaSehraway`; its author is @EklavyaSehrawat (gui/community.py note).

## Cost notes
- design (11.12): most turns went to writing 4 language files and to one wasted render: headless Chrome on Windows keeps
  the window at least ~500 px wide, so 390 px shots need an iframe wrapper (`U:/Temp/goggles-video/phone/_frame.html`)
  from the start; reuse `render.py` (shots/audit/brand/contrast) instead of writing a new one.
- plan (11.12): ~35 replies; most output went to 17 issue drafts and ~20 new-repo files (writing, not reading). Cheaper:
  batch 5-6 Writes per reply (done), keep one shared "Next step / credit" footer instead of retyping it, and give the
  stage a ready list of slugs+levels+labels so no design time is spent on the issue split; scratchpad checkers
  `doccheck.py` / `issuecheck.py` (U:/Temp/claude/s/771418777024/scratchpad) caught 3 wording faults in one run.
