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

Stage skills (vault):
- [x] 3. Vault note `01 - Projects/Shramko Goggles Link/Shramko Goggles Link — телефон в очки (план и запуск).md`
  (65 lines) and one link line in the hub: vault commit 8cfad31, pushed by vcommit.py to the private vault repo.
- [ ] 1, 2, 2a. Skill edits NOT applied: this session was not opened in the vault folder and may not write the vault's
  `.claude/`. Ready patch `C:/dev/ggl-wt/review-38/phone/skills-patch/`: `apply_skills_patch.py` (14 exact edits in 8
  skills, verbatim history of replaced text, lessons with the 16:40 quote, new playbook
  `project-kickoff/references/launch-unbuilt-direction.md`, lint after write). Check mode: 14 of 14 edits apply once,
  every body under 15000 chars (largest goggles 14991, goggles-contributors 14968), descriptions <= 200.
  Lead (a session opened in the vault): run it with `--write`, then `vcommit.py` on the printed paths.
- Fix in `/goggles` "Начало сессии" item 6: "Goggles 3 always on the laptop" contradicts 11.12 (1.6.8 G8 ran on Goggles 3
  on this PC); the item now says the bus decides and keeps the laptop task route. No other contradiction with 1.6.8,
  Integra supported, N3 not supported yet found in `/goggles` or `/goggles-smm`.
- `analog-g3` and `gsfpv` have no contributors part: no line added there.

Stage review (11.12): SHIP, details `C:/dev/ggl-wt/review-38/phone/review.md`.
- [x] Scan of 4 diffs + 17 drafts (banned, numbers, dates, "works", N3, safety, tokens 16/16 resolve)
- [x] Mobile 7ad98ff: Build screen doors (AI agent / you program, 4 languages, test NEG OK), 9 prototype links moved
  from the main repo to the mobile repo, one client per goggles, two unsourced claims reworded
- [x] Site 9238d9f: prototype copy + ecosystem.json synced (dead `tree/main/mobile` link gone), "at least 100";
  build 54 pages, check 26 passed 0 failed
- [x] Main: docs/ecosystem.md Mac/Linux simulator cells "beta"/"experimental"; drafts reworded (pilots asked, Yaros)
- Next: skills stage; lead: tokens in mobile repo then re-copy `ui/` to the site copy, deploy site before 1.6.9.

## Cost notes
- review (11.12): ~30 replies; most went to reading four diffs and fixing the same fact in 3-4 places (repo, site
  copy, drafts). Cheaper: one scanner script from the start (`review_scan.py` in the scratchpad), and a rule that the
  site copies the prototype only after the review stage, so a sync is not a fix.
- design (11.12): most turns went to writing 4 language files and to one wasted render: headless Chrome on Windows keeps
  the window at least ~500 px wide, so 390 px shots need an iframe wrapper (`U:/Temp/goggles-video/phone/_frame.html`)
  from the start; reuse `render.py` (shots/audit/brand/contrast) instead of writing a new one.
- plan (11.12): ~35 replies; most output went to 17 issue drafts and ~20 new-repo files (writing, not reading). Cheaper:
  batch 5-6 Writes per reply (done), keep one shared "Next step / credit" footer instead of retyping it, and give the
  stage a ready list of slugs+levels+labels so no design time is spent on the issue split; scratchpad checkers
  `doccheck.py` / `issuecheck.py` (U:/Temp/claude/s/771418777024/scratchpad) caught 3 wording faults in one run.
- skills (11.12): ~25 replies; the Write into the vault's `.claude/` was refused (session not opened in the vault), found only at
  the first Write, so the edits became a patch script. Cheaper: start this stage as a session in the vault folder, or
  say in the prompt up front that `.claude/` is read-only here and ask for a patch; size limits (goggles 14976 and
  goggles-contributors 14897 of 15000 chars) forced trims: a check mode that measures the body before writing saved turns.
