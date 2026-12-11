# Lane S (stats) — train 1.6.9: the anonymous version-stats switch

Branch `wip/169-stats` from `train-169`, worktree `C:/dev/ggl-wt/169-stats`. Brief: `C:/dev/ggl-wt/workflows/prompts/t169-lanes.md` "Lane S".

## Status

- [x] `gui/stats.py` (new): switch read/save (`window.stats`, off unless `true`), `plan` (startup / update with
      previous + first), `encode` (only the 6 keys, compact JSON, <= 1024 bytes or nothing), `run` (thread body: off =
      one settings read, nothing else; on = store `last_version`/`first_version` first, then one POST, timeout 4 s,
      no retry, one log line), `begin` (daemon thread `version-stats`; `--no-update-check` / `SHRAMKO_NO_UPDATE_CHECK=1`
      = nothing at all).
- [x] `gui/home.py`: `get_settings` gives `settings.stats`; `set_settings({'stats': bool})` (allowed during a session,
      it changes nothing in the picture); new keys `py.home.stats_invalid` / `py.home.stats_not_saved`.
- [x] `gui/host.py`: `start_version_stats(argv)` after `start_update_check` in `main` (never raises).
- [x] About screen (`gui/ui/screens/about.html`): checkbox + the text of what is sent; reverts on a refusal.
- [x] i18n: `about.stats_label`, `about.stats_note`, `py.home.stats_*` in all 7 files; `scripts/sync_shell_i18n.py` run.
- [x] Docs: `docs/FAQ.md` "Does the program send statistics about which version I use?".
- [x] Tests: `tests/test_version_stats.py` (new, 15). Existing tests adjusted: exact settings dicts get `'stats': False`
      (test_gui_i18n x2, test_gui_u161_quality x1); `test_gui_brand_links` names `stats.py` as an API exception
      (no UTM on an API POST); `tests/conftest.py` joins the `version-stats` thread like `update-check`.
- [x] Checks: 11 touched test files 270 passed, 4 FAQ-reading test files 59 passed; ruff clean; NEG OK twice (all three
      files: collection error; home.py + host.py only: 2 tests fail on the old code).
- [x] Commit 6a2fd1a; `scripts/scan_injection.py --diff train-169...HEAD`: 0 hard, 0 notice. Lane done; next: review stage.
- [x] Review (11.12): HOLD, `C:/dev/ggl-wt/review-38/t169/review-stats.md`. B1 blocker: `tests/test_gui_adversary.py`
      4 errors at teardown (host.main starts `version-stats`; conftest `_thread_folder` names the real APPDATA);
      base train-169 gives 8 passed. Minors m1 (lost update ping when offline), m2 (About note "program" vs "window").
- [x] Fix stage: B1 only (review way 1). `tests/conftest.py` `_thread_folder` for `version-stats` with `base=None`
      now names `dirname(gui.i18n.settings_path(None))` (the function the thread really calls, already pointed at
      tmp_path by `_window_language_is_english`); APPDATA only when gui.i18n is not loaded or the call fails. No
      program code changed. `test_version_stats.py + test_gui_adversary.py + test_gui_second_copy_box.py` in one
      run: 27 passed (was 27 passed, 4 errors). NEG OK (old conftest 1744e0f: adversary 8 passed, 4 errors); lane
      NEG again OK (train-169 home.py + host.py: 2 failed, 13 passed). ruff clean. m1/m2 left (minor, lead's call).
      Not verified by a test: that the guard still flags a thread whose settings_path is not redirected.

Decisions (for the reviewer):
- `platform` is `windows-x64` (not the brief's "windows"): the site's `PLATFORM_RE` fullmatches only
  `windows-x64|macos-arm64|macos-x86_64`, so "windows" would be dropped silently. Other systems send no platform.
- `lang`: the site's `LANG_RE` is `xx` or `xx-YY`; `zh-Hans` goes as `zh`.
- Switch off: no versions are recorded either (the brief's "Then store last_version" is inside "ONLY when the switch is on").
- The versions are stored before the POST; if that write fails nothing is sent (a start never counts one update twice).
- The switch lives on About (there is no Settings screen; About already shows the version and the update line).

Not verified: a live POST to the site (tests use a fake opener; no request was sent from here); the About screen in a
real window (no browser/pywebview run); the full gate run (lead).

## Cost notes

- 11.12 worker: most turns went to finding where things live (no Settings screen, the server's real platform/lang
  regexes, the three exact-dict tests and the brand-links rule). A line in docs/agent-map.md naming "settings switches
  live in home.get_settings + which screen" and the site's /api/version regexes would have saved ~5 turns.
- 11.12 reviewer: the blocker came from running the test files that call `host.main()` (grep `host.main(` in tests),
  which the builder's touched-files set missed; a note in docs/agent-map.md "a new thread in host.main -> run
  tests/test_gui_adversary.py + test_gui_second_copy_box.py" would have caught it in the build stage.
- 11.12 fixer: 8 turns; the review named the exact fix and "done", so most turns were reading the fixture and
  settings_path to confirm the thread calls the patched function at run time. Nothing cheaper beyond that.
