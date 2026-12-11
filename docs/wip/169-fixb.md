# Lane B (fixb), train 1.6.9: two goggles-path messages

Lanes prompt: `C:/dev/ggl-wt/workflows/prompts/t169-lanes.md` (Lane B). Base `train-169`, branch `wip/169-fixb`.
Hard limit: nothing new is sent to the goggles; parsing, logging and texts only. Not live-verified (no goggles in lanes).

## Status
- [x] C3: `deploy_goggles3.parse_device_row` (serial "(no serial number)" kept whole, state words incl. "no permissions");
  `Adb.devices` uses it; `find_goggles` still never asks a no-serial row (it never was: its state read "serial").
  Launcher: `other_adb_running()` (this PC's process list, read-only), `ADB_OFFLINE_TEXT` / `ADB_OFFLINE_STEPS` when
  every adb row is offline and only our adb runs (both branches of `adb_wait_text`); the evidence log names the row
  whole. Window: `gui/texts.ADB_OFFLINE_TEXT`, key `py.texts.adb_offline` in all 7 languages, shell.html synced.
  Tests `tests/test_adb_not_seen.py` (new C3 section): 70 passed with test_gui_i18n; NEG OK; ruff clean.
- [x] C5: `deploy_goggles3._LAST` keeps the raw answers `_selinux_is_permissive` / `_devmem_read` already got (no new
  command). After the write: "SELinux after the write, last answer: ..." in the log; when the first check had a
  SELinux word and the last poll answer has none (empty or only adb's error text), `_LAST['silent']` and deploy raises
  SystemExit(GOGGLES_SILENT_TEXT) instead of NOT_SUPPORTED (same exception, same unwind, same retry rule).
  A read-back with no answer raises `SelinuxNoAnswer` (subclass of SelinuxWriteMismatch: blocked, marker, no second
  write) and logs the silent text instead of RECOVERY; the launcher catches it before its parent (deploy and
  --uninstall) without RECOVERY. Real Enforcing and a wrong read-back byte: unchanged. Uninstall's own refusal text
  (VendorRefused) is unchanged on purpose (not in the lane).
  Tests `tests/test_selinux_no_answer.py` 16 passed; NEG OK vs 0fbe375 (12 of 16 fail on the old code, the 4 that pass
  pin unchanged behaviour). Related SELinux/deploy/adb/i18n tests: 315 passed. ruff clean.
- [x] scan_injection --diff train-169...HEAD: 0 hard, 0 notice.
- Not verified: anything on real goggles (no live runs in lanes); the real text adb prints for a no-serial row is
  reconstructed from adb's `%-22s %s` format, the report only had the old split.
- [x] Review (lead 38): HOLD, `C:/dev/ggl-wt/review-38/t169/review-fixb.md`. Blocker B1: `except deploy.SelinuxNoAnswer`
  (shramko_goggles_link.py:1880, :2090) and `deploy.GOGGLES_SILENT_TEXT` (:2109) raise AttributeError with the
  SimpleNamespace deploy fakes: 7 existing tests fail (test_launcher_tmp_refused, _rounds, test_screen_held x4,
  test_web360_fixd6c_launcher_gates). Nit n1 and m-292: no change (review says so).
- [x] Fix B1: both places now have one `except deploy.SelinuxWriteMismatch` that branches inside with
  `isinstance(e, getattr(deploy, 'SelinuxNoAnswer', ()))`; `getattr(deploy, 'GOGGLES_SILENT_TEXT', None)` at the
  retry text. The source-text test was replaced by behaviour tests (stream_rounds with SimpleNamespace fakes, with and
  without the new names; --uninstall through the rig). Old fakes unchanged. Same exceptions, same order, nothing new
  sent. 23 test files that fake deploy / drive stream_rounds or --uninstall + lane tests + i18n: all passed;
  NEG vs cddb441 OK (8 fail on the pre-fix launcher), NEG C5 vs 0fbe375 OK (15 of 20 fail); ruff clean.

## Cost notes
- C3+C5 in ~30 replies; most turns went to finding which helpers tests monkeypatch (`_selinux_is_permissive`,
  `_devmem_read`, SESSION replaced by a 3-key dict) and to the i18n inline table (`scripts/sync_shell_i18n.py`); an
  agent-map line "new py.texts key -> run sync_shell_i18n.py; tests patch dg.SESSION/_devmem_read" would save ~4 turns.
- Review (~25 replies): most went to the goggles-safety reading (selinux_permissive, stop paths, deadman for PR #292);
  the blocker was found by running every test file that fakes `deploy` (grep `SelinuxWriteMismatch=` in tests). A
  builder rule "a new `except deploy.X` -> run the files that fake deploy" would have caught it before review.
- Fix B1 (~12 replies): the fix was 3 lines; the turns went to replacing the source-text test with behaviour tests
  (finding the stream_rounds / rig fixtures) and to a test-name clash ruff F811 caught. The review's exact fix recipe
  plus its test-file list made it cheap; naming the fixtures (`test_launcher_131.rig`) in the review would save ~2.
