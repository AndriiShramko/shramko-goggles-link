# Lane `gui-a2-fix` (lead 26, 05.12): findings of the live G8 A2 on the 1.6.0 window

Task: `C:/dev/ggl-wt/review-26/gui-a2-fix.md`. Branch `gui-a2-fix` from `origin/train-gui` `11e8eda` (BASE).
No push, no merge; tests only (no launcher, no window, no goggles, no adb).

## Status
- [x] FA2-2a (device safety). Cause: every exit ended the process after a BOUNDED stop. `Session.clean_stop` joins
  the session thread for at most `JOIN_S` (`gui/stream.py` `_stop`, `th.join(self._join_s)`) and then returns
  STOP_LATE with the thread still inside its step; `gui/host.py` `Program._close_after_stop` / `on_signal` /
  `on_exception` / `at_exit` then went on to `quit()` -> `main()` returns -> `_stop_bundled_adb()` -> process exit,
  killing the daemon session thread mid-step (a step that takes the stop's Ctrl+C only when its adb call returns,
  e.g. `[1/6] SELinux permissive...`). A second `clean_stop` (at_exit) saw the stop event set and returned at once.
  Also a start that arrived after the exit's stop found no session was accepted and then killed by the exit.
  Fix: `Session.close_for_exit()` (run_session -> `fail('closing')` from here, under the session lock) and
  `Session.wait_ended()` (no upper bound; emits `stopping` + `EXIT_WAIT_TEXT` while it waits);
  `Program._exit_stop(reason)` = close_for_exit + clean stop + wait_ended, used by the window close, the fallback's
  tab close / no page (on_gone -> on_closing), signals, the window-loop exception and atexit.
  Test `tests/test_gui_exit_waits.py` (StuckCore blocks inside a start step, 5 exits x {deploy step, before checks}
  + start-after-exit + a quick-stop control): 12 passed; NEG vs 11e8eda (`gui/stream.py gui/host.py`): `NEG OK`
  (11 failed, 1 passed = the control).
- [ ] FA2-2b (who started the second session): next.
- [ ] FA2-1 (second copy lives > 5 min): cause found, not fixed yet: `gui/__init__.py` `launch()` -> `message()`
  -> `MessageBoxW` (modal, no timeout) in the windowed build with no console; plan: `MessageBoxTimeoutW` ~10 s.
- [ ] FA2-3 (options line in the run log): the console has no options line either (grep of the launcher and of
  21 run logs: none); plan: `WindowHooks.instance_guard` logs the session kind + options.
- [ ] Gate: `pytest tests/test_gui_*.py tests/test_update_notice*.py -q`, ruff.

## Cost notes
