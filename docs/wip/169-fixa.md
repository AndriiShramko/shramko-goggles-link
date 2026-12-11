# Lane A `fixa` (train 1.6.9): three PC-side fixes, no goggles path

Base: `train-169`. Worktree `C:/dev/ggl-wt/169-fixa`, branch `wip/169-fixa`. Task: `C:/dev/ggl-wt/workflows/prompts/t169-lanes.md` Lane A.

## Status

- [x] C4 report model: `orchestrator/feedback.py` `_ANSWER` reads 1.6.7+'s `identity before the encoder test: "..."`;
      a refusal's `DJI Goggles X found on USB` names the model when there is no answer and no bridge start line.
      Test `tests/test_gui_u161_s2_fix1.py::test_c4_the_report_names_the_goggles_the_run_found` (exact report lines,
      serial lines left out). NEG OK. Feedback/report tests: 204 passed.
- [x] C2 AMD names miss AMF: `eyepiece-pc/eyepiece_pc.py` `adapter_vendors`/`encoder_possible` decide by PCI vendor
      id when known (`gpu_probe.VENDORS`), else by the old vendor substring plus brand words; `orchestrator/winpnp.py`
      `pci_vendor_id`, `display_adapters(with_ids=True)` (default call unchanged). Tests `tests/test_probe_stats.py`
      `test_c2_*`; NEG OK; adapter/encoder/winpnp tests 949 passed, 3 skipped. On this PC (RTX 4090) the real call
      gave vendor_id 0x10DE; no AMD card here, so the AMD path is checked by tests only.
- [x] C1 exclusive fullscreen restart (commit d7cd61a): `_stream_one` waits `MODE_RESTART_S` 0.2 s after a ddagrab
      end whose stderr has "Generic error in an external library" and >= 30 shown frames, and logs `MODE_CHANGE_HINT`
      once per run (`total['mode_hint']`); every other end keeps 1.0 s, quick fails (< 30 shown) unchanged.
      Test `tests/test_fullscreen_mode_restart.py` (6, stand-in session with the report's stderr); NEG OK (ref fce8945,
      the commit before C1); other `_stream_one`/timeline tests 169 passed. The hint is an English log line like the
      other capture lines (no i18n key; log lines are not translated).
- [x] ruff on changed files: all checks passed; `scripts/scan_injection.py --diff train-169...HEAD`: 0 hard, 0 notice.
- Not verified: no live run (no goggles, no exclusive-fullscreen game, no AMD card here); the copy-path/fps step at
  2560x1440 after a restart (`session_gpu_chain`) is unchanged by design.
- [x] Review stage: HOLD, 1 major (M1). See `C:/dev/ggl-wt/review-38/t169/review-fixa.md`. The C1 hint is only a
      run-log line; `gui/stream.py` `line()` drops it, so window users never see it. Reruns: 30 passed;
      related selection 490 passed, 3 skipped; NEG OK x4.
- [x] Fix stage M1: `gui/stream.py` `MODE_CHANGE_LINE` + `mode_change_line()` (once-flag `_mode_said`, called from
      `line()`) turn the first hint line of a session into ONE `notice` `{kind, id 'mode_change', n 0, gpu None, text}`;
      `gui/jsapi.py` notice contract lists `mode_change`; `home.html` `#home-pic-mode` shows `ggl.t('home.mode_change')`
      (cleared on 'starting', follows the language); key `home.mode_change` in all 7 `gui/ui/i18n/*.json` (English =
      `MODE_CHANGE_HINT`), `shell.html` inline table synced by `scripts/sync_shell_i18n.py`. Tests: 2 new in
      `tests/test_fullscreen_mode_restart.py`; that file + `test_gui_i18n.py` + `test_nvenc_old_driver.py` +
      `test_gui_contract.py`: 80 passed; the 57 test files that use gui.stream/jsapi/home.html: 821 passed. NEG OK vs
      d7cd61a (stream.py, home.html, en.json swapped: 2 failed). ruff: all checks passed. Not verified: the hint in a
      live window (no exclusive-fullscreen game run here).

## Cost notes

- fixa: most turns went to finding where the report lines and log formats live (reports JSON layout, which log line
  names the model); a short "report JSON: diagnostics.runLog is a list of lines" note in agent-map would save 2 turns.
- review fixa: most turns went to tracing whether a log line reaches the window (gui/stream.py line() -> notice ids ->
  home.html). One agent-map line, "window shows only status/notice events, not raw log lines", would save 4 turns.
- fix fixa: the review named every file and the pattern, so ~12 turns; most went to Edit needing a Read per file
  (7 i18n files done by one insert script instead). A lane prompt line "a new window text = notice id + i18n key +
  sync_shell_i18n.py" would have avoided the review round entirely.