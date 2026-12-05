# Lane `fix-stop-at-selinux` (lead 26, 05.12): an exit during `[1/6] SELinux permissive...` leaves no trace

Task: `C:/dev/ggl-wt/review-26/fix-stop-at-selinux.md`. Branch `fix-stop-at-selinux` from `origin/train-gui` `70e0bda`
(BASE). No push, no merge; tests only (no launcher, no window, no goggles, no adb).

## Status
- [x] FA3-1 route (read, evidence `g8a3/F2`, `F3`, `W5`). No other route: the exit IS the window's clean stop.
  `gui/host.py` `Program._exit_stop` -> `Session.clean_stop` -> `gui/stream.py` `_stop` -> `LauncherCore.interrupt`
  -> `_interrupt_thread` (BASE stream.py:499, PyThreadState_SetAsyncExc) lands KeyboardInterrupt in the session thread
  inside `deploy_goggles3.selinux_permissive` -> `_selinux_address` -> `selinux_candidates` (the structural search:
  the logs of the same goggles say "search, firmware unknown"; read-only). Then `deploy()`'s `except BaseException`
  (BASE deploy_goggles3.py ~943) skips `stop_receiver` by design (closed folder, `first` and not `selinux_wrote`)
  and logs nothing; the launcher's `stop_once` (shramko_goggles_link.py 1713) is a no-op (nothing written);
  `request_stop` logs only when `session_active` (nothing written -> no `window stop:` line); the thread ends
  code 0 -> `_stop` joined, clean (W5 page: stopping -> ended 0.2 s) -> `quit()` -> `host.main` returns ->
  `sys.exit(main())` (host.py:698) rc 0. Not deadman (it would log "... exit after" and rc 130).
  Permissive provably NOT left: `log_only` writes and flushes each line; "SELinux state at ...: one byte write" is
  logged before the flag and before the devmem write, and it is absent in all 3 logs (present in F2 s1, F4, W1);
  had the flag been set, the unwind runs `stop_receiver`, which logs.
- [x] FA3-1 fix. `deploy_goggles3`: `STOPPED_BEFORE_SELINUX` logged by deploy's unwind on a KeyboardInterrupt
  before the write (closed-folder order; console and window share it, so the console's silent Ctrl+C there is fixed
  the same way); `WriteHold` / `WRITE_HOLD` around the flag + the one-byte write + its read-back. `gui/stream.py`
  `LauncherCore.interrupt`: inside the hold the window's Ctrl+C is deferred (`WRITE_HELD_LINE` logged) and raised by
  the hold right after the read-back, so deploy's unwind runs `stop_receiver` (the [2/6] restore); elsewhere it is
  sent at once as before. Console Ctrl+C not deferred (it reaches the adb child too; the flag set before the write
  covers it, 1.5.1 unchanged). Test `tests/test_gui_stop_at_selinux.py` (real `deploy()` in LauncherCore +
  WindowHooks + Program exits, device steps faked; 3 routes x {search, write} + console + hold unit): 8 passed;
  NEG vs 70e0bda (`orchestrator/deploy_goggles3.py gui/stream.py`): `NEG OK` (8 failed: 3x "the stop tore the
  SELinux write", console: line absent).
- [x] Gate: `pytest tests/test_gui_*.py` + the 23 `tests/test_{deploy,fix_tmp,selinux,deadman,watchdog,blind,
  end_state,ctrl_c}*.py`: 861 passed (547 s; ran with FA3-3/flush in, before the opener thread); after the opener
  change `tests/test_gui_fallback_quiet.py`: 3 passed (no other test calls `run_browser`). ruff on the 3 touched
  sources + 2 new tests: clean.
- Not verified: live window / fallback on real goggles (tests only by the task rule); that the async Ctrl+C never
  lands between the hold's lock and its first call (CPython eval-breaker detail; if it does, it lands before the
  write's adb call, the flag is set, the restore reads enforcing); FA3-2b's cause on the live copy.
- Left: nothing in the task's list. Not done: a "nothing changed" line for a stop BEFORE `[1/6]` (take_guard may
  have started a watchdog there, so the sentence would not be true; out of the `[1/6]` scope).
- [x] FA3-3: `gui/host.py` `QuietHTTPServer.handle_error` drops ConnectionAborted/Reset/BrokenPipe (a closed tab's
  long poll) silently, other errors keep the standard traceback. FA3-2a: the URL line `print(..., flush=True)`.
  Test `tests/test_gui_fallback_quiet.py` (2 tests): NEG vs 70e0bda (`gui/host.py`): `NEG OK` (2 failed). Commit 6a487e7.
- [x] FA3-2b (no exit with no page): probable cause, NOT proven from the evidence: G8's `BROWSER` stand-in is
  `C:/Windows/System32/cmd.exe` (g8a3/tools/g8.py:33); `webbrowser.open` -> `GenericBrowser` -> `Popen` + `p.wait()`,
  so `run_browser`'s main thread waited for an interactive cmd.exe and never reached its `done` loop: no exit could
  end the process. (The user's default browser goes through `os.startfile`, which returns at once.) Fix: the opener
  runs on a daemon thread. Test `test_an_opener_that_never_returns_does_not_hold_the_exit`: NEG vs 6a487e7
  (`gui/host.py`): `NEG OK`. Not explained: what let that copy exit 7 s after the later tab close.

## Cost notes
- ~33 replies: the most went to the gate (9 min, run twice because the first ran from `tests/` and failed to import)
  and to the NEG output (neg_control prints only the tail: `--tb=line` + grep is needed to see the reason). Cheaper:
  a task line "run pytest from the repo root, deploy tests take ~9 min" and "G8's BROWSER stand-in is cmd.exe".
