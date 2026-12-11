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
- [ ] C. Issue drafts `C:/dev/ggl-wt/review-38/phone/issues/` + `index.json`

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
