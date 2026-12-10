# u166-adbmsg: no adb found must end with a clear Problem line

## Status
- [x] Cause: the window session (gui/stream.py LauncherCore.run) returned the SystemExit text to the window but never wrote the console's `Problem:` line to the run log (only launcher run() does).
- [x] gui/stream.py: `_problem_line` for SystemExit text and Fatal.
- [x] orchestrator/deploy_goggles3.py: NO_ADB_TEXT (source run: platform-tools, PATH / SHRAMKO_ADB, project page); BUNDLED_ADB_TEXT names the project page. Adb choice unchanged.
- [x] tests/test_adb_missing_message.py; tests/test_find_adb.py updated.
- [x] NEG control (see commit message / lead).

## Cost notes
- Most turns: finding why no Problem line (window path differs from run()); a quoting slip in a python heredoc edit. Use Edit for multi-line replacements.
