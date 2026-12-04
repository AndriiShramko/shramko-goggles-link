# Train GUI, lane `gui-andrey`: the owner's message of 04.12 ~22:50 into the 1.6.0 window

Task: `C:/dev/ggl-wt/review-26/gui-andrey.md` (lead 26, 04.12). Worktree `C:/dev/ggl-wt/gui-andrey`, branch
`gui-andrey-1204` from train-gui `17bec4d` (BASE). No goggles, no adb, no USB, no real window, no launcher run.

## Entry points
| What | Where |
|---|---|
| UTM helper (one place) | `gui/links.py` `tag(url, campaign, content, version=None)`, `TAGGED_HOSTS` |
| Update notice in the window | `gui/update.py` `UpdateApi` (namespace `update` in `gui/jsapi.py`), started by `gui/host.py` `main()` |
| Weekly honor board | `gui/community.py` `view()`, `WEEK_DAYS` |

## Status
- [x] 1. Brand: `by Shramko Team` (shell header), About line `by Shramko Team: Andrii Shramko and the community`.
  No other user text said "by Shramko" (packaging: a licence line "used by Shramko Goggles Link", kept).
  `tests/test_gui_brand_links.py`.
- [x] 2. UTM on every link to our own sites, per button: `gui/links.py` `tag()` (hosts gsfpv + drony-bydgoszcz only,
  raw query kept, old utm_* replaced, fragment last). Simulator `sim_fly/sim_more/sim_sound` (campaign gsfpv);
  Community tags at `open()` (content `board`, `person`, `author`, `join_<action>`, fixed link ids); the screen
  still shows plain links. FAQ/help/report screens have no link to our sites (checked by grep). Update banner: item 4.
- [x] 3. Honor board = this week: `community.week_of()`, `view()` board rows `{name, login, url, date, items<=3}`,
  `BOARD_SIZE` 8 people, `BOARD_ITEMS` 3, `WEEK_DAYS` 7; heading `Honor board of the week`, empty text; lane-d.md
  schema note (weekly rebuild). No "daily" wording was in the code.
- [ ] 4. Update notice in the window.
- [ ] 5. Who counts as a contributor (no `recommendation`).
- [ ] 6. ruff, gui + update tests, NEG against BASE.

## Cost notes
