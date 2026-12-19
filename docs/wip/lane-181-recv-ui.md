# Lane 181-recv, UI worker: the Home tab "Goggles → PC" (beta)

Backend contract (other worker, gui/recv/*, jsapi.py): `receive.state()` -> {phase, message, detail, preview_url, recording,
record_file, folder, stats{width,height,fps,mbps,pictures,dropped,seconds}, can_start, net}; calls start({record}), stop(),
record(on), setup_network(), choose_folder(), open_folder() -> {ok, message, detail}. This worker does not touch gui/recv/*,
gui/jsapi.py, gui/host.py, tools/, tests/test_recv_*.py.

## Status
- [x] i18n: 39 new `shell.rx_*` keys + 4 changed `shell.recv_*` values (tab_recv, badge, title, help_h) in all 14 files;
      11 stale keys removed (recv_status, recv_lead, recv_known, recv_k1-4, recv_clean_h, recv_clean, recv_plan_h,
      recv_plan); en.json synced into shell.html (`scripts/sync_shell_i18n.py`)
- [x] shell.html: CSS (inside the u167 block, no hex colours, no motion), panel markup, JS (poll, render, calls, fullscreen)
- [x] tests/test_gui_u167_recv_tab.py + tests/u167_recv_fake_api.js adapted to the new truth (38 passed with u161_s2)
- [x] tests/test_gui_181_recv_tab.py + tests/r181_recv_fake_api.js (headless Edge, one run per module, 10 tests)
- [x] negative control per new test (neg_control.py, --ref edf932e6, files shell.html + 14 i18n json):
  - NEG OK test_every_backend_message_and_every_rx_key_is_in_all_14_languages_in_its_own_words
  - NEG OK test_the_english_claims_nothing_beyond_the_brief
  - NEG OK test_the_panel_markup_has_the_picture_the_controls_and_icons_on_every_button
  - NEG OK test_idle_shows_the_idle_message_start_and_the_help_steps_as_a_list
  - NEG OK test_the_setup_button_shows_only_on_needs_setup_and_calls_setup_network
  - NEG OK test_start_sends_record_from_start_and_the_picture_is_set_once_per_url
  - NEG OK test_stats_line_and_quality_hide_unknown_parts
  - NEG OK test_record_toggles_and_shows_rec_with_the_file
  - NEG OK test_stop_full_screen_folder_and_backend_messages
  - NEG OK test_polling_stops_when_the_tab_or_the_window_is_hidden
  - extra mutants on the new code: src set on every poll -> the src-once test fails; no rxSync() in selectTab -> the
    polling test fails (1 failed each)
- [x] run: test_gui_181_recv_tab, test_gui_u167_recv_tab, test_gui_ui_rules, test_gui_i18n, test_i18n_all_keys,
      test_gui_168_building, test_gui_u161_s2: 156 passed. Note: the brief's `tests/*i18n*` glob also picks
      tests/u161_i18n_fake_api.js and pytest then printed "no tests ran"; list the two i18n test files by name.

## Texts fix 18.12: DJI's real setting names (commit "recv texts:")
- [x] `shell.rx_help_steps` 5 new steps + new `shell.rx_help_no_picture` in all 14 files, en synced into shell.html
      (`scripts/sync_shell_i18n.py`), `<p class="rxnote">` under `#rx-steps`; Mac ReceiveTab steps + no-picture line +
      two status lines, de.lproj (7 keys replaced, 1 added); netsetup.py / setup-usb.ps1 error, usbnet.py errors,
      recv.py checklist, README, docstrings (gui/recv/*, jsapi, gl_receive), RECEIVER-DESIGN (fact + open question),
      AGENT_PROMPT, PLAN, research/goggles-liveview-bitrate. Left as is: research/goggles-clean-picture.md:31 (a quote).
- [x] guard tests/test_gui_181_recv_steps.py (27): NEG OK for all 5 tests (--ref ca6a200f, 27 files swapped)
- [x] run: steps + 181 tab + u167 + ui_rules + gui_i18n + i18n_all_keys + mac_app_contract 175 passed; test_recv_* +
      test_goggles_recv* 113 passed; mac-app/backend/tests unittest 141 OK (6 skipped)
- [ ] live check: Wi-Fi tile on or off (knpuma vs DJI note); then fix step 3 and the no-picture line if DJI is right

## Live fixes 18.12 (after the first live run, firmware 01.00.16.00)
- [x] 1 Start does the network step: `ReceiveApi.start` reads the net state fresh (Windows) and on needs_setup runs
      `setup_network()` first; cancelled / failed is the answer and nothing starts. Guards in tests/test_recv_api.py
      (`test_start_*`, fixture never reaches the real netsetup.setup): NEG OK (--ref b82aaa81, api.py swapped)
- [x] 1 texts: rx_admin_note, rx_msg_needs_setup, step 5 of rx_help_steps say "after each goggles power-on" (14 files)
- [x] 2 one arrow on "On the goggles" (`.rxhelp>summary` marker hidden, chevron kept); OSD row without the repeated
      label (14 files; en keeps "the goggles decide it", pinned by test_gui_u167_recv_tab)
- [x] 3 honest analog row (14 files; u167's pin of the old text replaced), RECEIVER-DESIGN "Measured 18.12" + status
      line, tools/goggles-recv/README setup "after each power-on" + "only the O4 picture"
- [x] guard tests/test_gui_181_recv_live1812.py (45): NEG OK, 45 of 45 failed on 785ff6c2 (17 files swapped)
- [x] run: live1812 + steps + 181 tab + u167 + gui_i18n + i18n_all_keys + ui_rules a/b/c + test_recv_api/fixes/
      netsetup/session + test_goggles_recv* : 304 passed, 9 skipped
- Mac side left as is: gl_receive.py / Swift have no needs_setup (RNDIS over libusb, no Windows address step).
- Not changed: the analog panel's `.anafold>summary` folds use the same chevron without hiding the marker, so they
  likely show two arrows too (not checked in the window; another lane's panel).

## CVR correction 18.12 (public projects: CVR on = the goggles' own screen)
- [x] shell.rx_analog in 14 files + shell.html (the `<li>` default by hand, the inline JSON by sync_shell_i18n.py): no
      "only the DJI O4 picture"; analog and the goggles' menus through this tab are being checked on the goggles now
- [x] docs: PLAN Track A, RECEIVER-DESIGN clean feed + Measured 18.12 (CVR at its default, state unknown), AGENT_PROMPT
      step 3, research/goggles-clean-picture "Update 18.12", tools/goggles-recv/README: what knpuma/goggle-3-liveview,
      AeroCrafter/Goggles3-Toolkit and gogglecast report, "not yet checked on our goggles", entry hidden without a
      linked aircraft (list ends at "Air Unit Storage", 01.00.16.00)
- [x] guards: live1812 analog row (no O4 / Live View / per-language "not yet" or "only"; says "checking"), design-doc
      and README facts, the four CVR docs; u167 pin. NEG OK --ref 935c9fb6 (20 files swapped): 20 failed, 30 passed
- [x] run: live1812 + 181 steps + 181 tab + u167 + gui_i18n + i18n_all_keys + ui_rules a/b/c: 231 passed
- [ ] live check with the drone on: set CVR on, then analog / menus / home screen through the tab; row and docs follow

## Open (for the lead)
- Not verified in the real pywebview window: the MJPEG <img> from the backend's /recv/live.mjpg, the Fullscreen API on
  the picture inside WebView2, and the real receive.* replies (backend not merged into this run; fake API only).
- `shell.building_recv*` in Build it with us still says "Nothing in this program receives video from the goggles yet"
  (guarded by tests/test_gui_168_building.py, outside this tab): needs new words in 14 languages once the lead decides.
- (done 18.12, backend doc F3) gui/jsapi.py:345 docstring now says what the Goggles -> PC tab does.
- Exact goggles menu path in `shell.rx_help_steps` and the OSD line: the lead corrects after the live check.

## Decisions
- `rx_setup_note` dropped: the coordinator's `shell.rx_admin_note` (18.12) sits next to the setup button instead.
- `shell.rx_help_steps`: the coordinator's exact 5 steps (18.12); DJI's English setting names stay in quotes untranslated
  in every language. Corrected 18.12 after the live look (firmware 01.00.16.00): "Settings" → "About" →
  "OTG Wired Connection to Computer" (a submenu, greyed out while the cable is in: step 1 is now "unplug"), step 3
  "Share Liveview to Mobile Device via Wi-Fi" ON per knpuma (DJI's tile note says the opposite: open question in
  RECEIVER-DESIGN section 2), new key `shell.rx_help_no_picture` under the steps list.
- Polling: setTimeout chain, one call in flight; runs only while `#tp-recv` is not hidden and `document.hidden` is false.
  Hiding the panel also drops the img src (the MJPEG stream stops loading) and leaves full screen.
- preview_url is used only if it is a path of the local server (starts with one `/`); set once per URL.
- Call replies: shown under the buttons when `ok === false` or a `detail` came (e.g. saved file path); the status line is
  always the last state() message + detail. An unknown message key shows `shell.rx_msg_error`, never the raw key.
- Record is enabled only while running (preparing … live); "Record from start" checkbox is disabled while running.
- Full screen button: icon `monitor` (no fullscreen symbol in icons.svg; not adding one keeps the sprite test unchanged).
- The Build-it-with-us item `shell.building_recv*` ("Nothing in this program receives video…") is NOT changed here: it is
  guarded by tests/test_gui_168_building.py and outside this tab; the lead decides (open item).

## Cost notes
- UI worker 18.12: most turns went to writing 14 translations (one JSON data file + apply script in the scratchpad, then a patch file when the coordinator sent exact steps mid-task); cheaper: get the final help text and notes before writing languages. Tests passed first run because the fake records calls and the harness snapshots the DOM per step.
- Texts fix 18.12: most turns went to the 14-language rewrite, done twice because the coordinator corrected steps 2-3
  mid-task (one data file + one exact-replace script for all 27 files kept it to ~20 replies); cheaper: send the
  final wording (and open questions) before the worker starts translating.
- Live fixes 18.12: one extra round because test_gui_u167_recv_tab pins exact English (OSD "the goggles decide it",
  the old analog line); cheaper: grep tests for the English strings to be changed before writing the translations.
- CVR correction 18.12: ~12 replies; one extra test run because sync_shell_i18n.py updates only the inline JSON, not the
  `<li data-i18n>` default text in shell.html; cheaper: grep shell.html for the old English before running tests.
