# Lane t1-f: calm notice, no typed consent (owner requirement R40)

Brief: `C:/dev/ggl-wt/tone-brief.md` (not in git). Branch `t1-f-calm-notice`, base `t1-d-deadman` (f108250).
Details URL the program prints: `https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/safety/`
(`DETAILS = PAGE + 'safety/'` in `shramko_goggles_link.py`; the site lane creates the page).

## Status

- [x] 1. First-run prompt replaced: `show_start_notice()` prints `notices.START` on every start, logs
      version + SHA-256, asks nothing; `require_consent()`/`consent_path()` removed; old consent.json ignored.
- [x] 2. Texts: `notices.START` replaces `BANNER` + `FIRST_RUN`; `RECOVERY`, `UNINSTALL_DONE` calmer;
      refusals (`refuse_service_mode`, `not_goggles3_text`, `device_profiles` why/SUPPORTED_TEXT) calm, with
      where to follow the work. No condition, check, timeout or device-operation order changed.
- [ ] 3. Documents: docs/warnings.md (complete details), README top (three layers), docs/FAQ.md, SECURITY.md.
- [x] 4. Details link derived from `PAGE`.
- [x] 5. Tests: `tests/test_start_notice.py` (no input on start path, <= 4 lines + terms + URL, log line,
      old consent.json untouched, banned-phrase scan); `tests/test_notices.py` updated; stub name in
      `tests/test_deploy_guard.py`; simulation scene `first_run_consent` -> `start_notice`.
      NEG control (old launcher + old notices.py): NEG OK, failed with "the start path read the keyboard".
- [ ] 6. Status file final: live gate, release notes, cost notes.

## For the live gate

## For the release notes

## Cost notes
