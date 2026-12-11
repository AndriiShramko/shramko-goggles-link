# Phone to goggles launch (lead 38, 11.12.2026): lane status

Branch `wip/phone-launch`, base `bfe05ea`. Rules: `C:/dev/ggl-wt/workflows/prompts/phone-common.md`, stages in
`phone-stages.md`. Hand-over folder `C:/dev/ggl-wt/review-38/phone/`; renders in `U:/Temp/goggles-video/phone/`.

## Status

Stage design:
- [x] `mobile/ui/` prototype: index.html, styles.css, app.js, i18n en/pl/uk/ru, ecosystem.json; test `tests/test_mobile_ui.py`
- [ ] `mobile/brand/` SVG masters (generator `mobile/brand/make_brand.py`), PNG renders on U: only
- [ ] `mobile/ui/README.md` (how to open, structure, ecosystem.json format, how a native shell wraps it)
- [ ] screenshots 390x844 en + ru, audit, one phrase per image in `review-38/phone/design-report.md`, fixes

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
