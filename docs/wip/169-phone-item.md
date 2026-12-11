# Lane 169-phone-item (release 1.6.9): "Phone apps (Android, iPhone)" in the Being built now list

Worktree C:/dev/ggl-wt/phone-item, branch wip/169-phone-item, BASE bfe05ea (release 1.6.8 merged). Stage "announce" of
the phone-to-goggles launch (lead 38; prompts C:/dev/ggl-wt/workflows/prompts/phone-common.md, phone-stages.md).
Texts and links only; no goggles, no device code.

## Status

- [x] Feed or window? Window. `community.json` alone cannot add a Being built now item: the list is fixed HTML in
      `gui/ui/shell.html` plus fixed `LINKS`/`BUILDING_DOORS` in `gui/community.py`, and `gui.community.validate()`
      drops any key outside schema 1 (recon.md part 2, C:/dev/ggl-wt/review-38/phone/recon.md). So the item ships
      with the next release (1.6.9). The feed could still add a "Join us" entry for installed 1.6.8 (English only,
      `JOIN` in tools/community/build_feed.py, `review_hosts` must carry flyreelstudio.eu); NOT done here, the stage
      asked for the window item; the lead decides.
- [x] A. Item in `#building` between "Stream from the goggles to a PC or phone" and N3: title "Phone apps (Android,
      iPhone) — in development, prototype", text (plan: phone screen in Goggles 3 or Integra, a phone game; only a
      clickable prototype that does not stream, not tested on goggles; N3 not supported yet; contributors wanted:
      programmers and people with an AI agent), button "Open the project page" (`data-built="phone_page"`).
- [x] B. `LINKS['phone_page'] = https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/phone/` (the site stage's
      page, English: the site has pl/en/uk/ru, the program 7 languages; one exact URL keeps open() strict),
      `BUILDING_DOORS` gets it; open() tags it via gui/links.py (campaign community, content phone_page).
      gui/jsapi.py docstring updated. The window's JS needed no change (it iterates `r.building`).
- [x] C. Keys `shell.building_phone_t`, `shell.building_phone`, `shell.building_phone_btn` in all 7 language files
      (en ru uk pl hu tr zh-Hans, all translated, no English fallback); inline i18n-en synced by
      scripts/sync_shell_i18n.py.
- [x] D. Tests: new tests/test_gui_169_phone_item.py (3 tests: place and one button, exact tagged link and foreign
      URLs refused, every language labelled prototype / does not stream / N3 not supported, no date, no number, no
      banned phrase). tests/test_gui_168_building.py: `BUILDING` now has phone_page (so its headless Edge run presses
      the new button too), `PLAIN` = the links open() passes on untagged.
      Run: 16 touched test files (169, 168, gui_i18n, gui_community, gui_ui_rules, start_notice, u166_analog,
      u167_recv_tab, brand links, contract, discord, u161_s2): 275 passed, 0 skipped (Edge present). ruff: clean.
      NEG OK vs bfe05ea (old community.py, shell.html, 7 i18n files): 3 failed of 3.
- [x] E. Mac app: NOT changed. It has no Being built now list and no list of projects: `mac-app/app/Sources` has one
      sister-project sheet (`AnalogSheet.swift`, `ProjectLink.analog*`) and fixed DoorCards. A phone item there =
      new `ProjectLink` case + a card (CommunityBar/PeopleSheet) + `de.lproj` string + a Mac build, which this
      Windows PC cannot compile or test; left for a Mac lane.

Not verified: how the item looks (no screenshot; `edge(tmp_path, shot='build', png=...)` in
tests/test_gui_168_building.py makes one); that the site page exists at that URL (site stage, branch wip/phone-page,
not deployed: until the deploy the button opens a 404); hu/tr/zh-Hans wording by a native speaker. README "Being built
now" (line ~102) not touched (plan stage / lead).

## Cost notes
- announce (11.12): ~20 turns; most went to reading the 1.6.8 list, its test and the fake API to see what a 4th
  item breaks (the 168 test pinned the list to exactly three links). Cheaper: recon.md naming the test lines that pin
  the list, and a list test that reads BUILDING_DOORS instead of a copy.
