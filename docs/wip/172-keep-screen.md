# 172-keep-screen: PC screen with Analog FPV Keep installed; no dead end after a failed restore (1.7.2)

Branch `fix/172-ram-json` (worktree `C:/dev/ggl-wt/172-ram`), on top of ef25559 (rule R reads `tgd status` JSON).
Base for RESUME-FIRST: `ef25559`. Lead: lead 38. No push, no tag, no goggles (the lead runs G8).

## Why (owner, 14.12.2026, after trying 1.7.1 on two laptops)
Owner's words (Russian, translated): "I do not like at all that analog must be removed from the goggles to play a
simulator with the screen streamed to them. It must be: I install analog on the goggles and at any time I can connect
them as a monitor and fly my simulator or watch VR videos." And: "it tells me to press Check my goggles first, but
there is no such button, and I cannot remove it from the goggles" / "can't uninstall analog and can't use goggle link".

Facts from his reports (A-20261214-0018..0022, 1.7.1, Goggles 3 fw 01.00.1600):
- Try ran (picture clear), End ended `not_restored`, later `error`; the panel then said "Press Check my goggles first."
  (`analog.code.not_checked`) with no Check button; the PC screen stayed blocked (`after_try` gate).
- Cause in code: `choose_row` (gui/analog.py ~491) gives the `not_restored` row only `retry_restore` + `report`;
  `retry_restore()` -> `_act()` refuses `not_checked` whenever `self._read` is not ok. The read is dropped by a new
  window (fresh panel), by `_choose()` (another row picked on the Goggles screen), by a `changed` refusal. The
  `not_restored` fact is saved in panel-state.json, so the dead end survives a restart and a power cycle.
- Keep + PC screen: `pc_screen_gate()` -> `keep_gate()` returns 'keep' -> ANALOG_KEEP_TEXT ("press Remove ..."), on
  purpose in 1.7.1 (comment at gui/analog.py ~1566: "until coexist rule B or C is built and tested"). The coexist path C
  exists in the launcher (orchestrator/tg_coexist.py `decide` -> 'C', `handover`: P1 question, then `tgd stop`, the
  analog paused until power-off), used by `--cli --pause-analog`; the window answers P1 with no
  (`WindowHooks.ask_pause`, gui/stream.py ~1020, `no_dialog` -> refusal P1_win). Rule R was broken (fixed in ef25559).

## Tasks
1. Dead end after a failed restore (gui/analog.py):
   a. `retry_restore()`: when there is no ok read, run the Check first on the chosen row (same as the page's
      `check(name)`), then, if the read is ok and the restore is still needed, act; if that Check's read cleared the
      fact (item b), return ok with the snapshot (nothing more to do).
   b. A stock read (the `_note_stock` conditions: known bus key, state not_installed, stock_now true, nothing in memory)
      also clears `not_restored` and `restore_verb`.
   c. The `not_restored` row offers `check` as a visible action too (primary stays `retry_restore`), so a person is
      never told to press a button the row does not show. Check every other row whose texts tell the person to press
      Check my goggles (grep `press Check` / `Check my goggles` in gui/ui/i18n/en.json `analog.row.*` and
      `analog.code.*`): each must show the Check button in that state, or its text must not ask for it. List what you
      changed in Status.
2. Keep + PC screen from the window (owner's requirement above). The design stays: the PC screen pauses Analog FPV
   until the next power-off, after the person's yes to P1 (tg_coexist TEXTS['P1']); radio-safety refusals B1, B1_on,
   B1_o4, B2, B2b, B4, B7, B7b stay as they are (no `tgd stop` while the analog picture runs: the O4 radio can stay in
   reset until power-off).
   a. The window gets the P1 question: when a Start of the PC screen (Home and the other Start buttons that run a
      Goggles 3 session) would hit the 'keep' gate, the page shows the P1 text with Continue / Cancel instead of the
      Remove text; Continue starts again with the person's consent; `WindowHooks.ask_pause` returns True only with that
      consent for this one start (logged), else stays as today (no dialog -> P1_win). Reuse the existing consent
      pattern of the window (the bridge risk box / `risk_ack`, the N3 report consent) instead of a new mechanism.
   b. `pc_screen_gate`: 'keep' no longer refuses a start that carries the consent; without consent it returns a code
      the page turns into the P1 question (not the Remove text). 'after_try', 'power_cycle', 'analog_busy' unchanged.
   c. The P1 question text and any new window text: English in the code, i18n keys for every language file in
      gui/ui/i18n (follow tests/test_i18n_all_keys.py; a translation you cannot write well: say so in Status, use the
      English text as the existing tests allow).
   d. The console path (`--cli --pause-analog`) unchanged.
3. Tests for 1 and 2 (fake panel/runner/adb, as the existing tests/test_analog_*.py and tests/test_gui_*.py do), each
   with a negative control on ef25559 (`neg_control.py`). Then `python scripts/gates.py` G1-G6 from this worktree's
   environment (`C:/dev/ggl-wt/ENV.md`).

Rules: device-safety rules of docs/wip/train-plan/00-common.md; never run the launcher or the window "to check
arguments"; no adb, no goggles. Files you may change: gui/analog.py, gui/stream.py, gui/jsapi.py, gui/home.py,
gui/ui/** (pages, i18n), tests/**, this file. Anything else: write a request in Status.

## Status
- [x] 1a retry_restore checks first (`AnalogApi.retry_restore`: no ok read -> `check(self._chosen)`; a Check that
      cannot read answers `not_read:<why>`, a refused Check its own code; a stock read that cleared the fact -> ok,
      nothing run; else the restore on that read)
- [x] 1b stock read clears not_restored (`_note_stock`: not_restored=False, restore_verb=None, same conditions)
- [x] 1c Check visible where a text asks for it. `choose_row` adds `check` to the actions of rows `CHECK_ROWS`
      (newly: not_restored, lock_held, removed, firmware_changed; adb_other, goggles3, dji_assistant, not_read had it)
      and of any row while the answer's code or the last code asks for Check (`asks_check`: every code except
      `NO_CHECK_CODES` and the row-says codes = shell.html ANA_ROW_SAYS; analog.code.other/usb ask too). Refusals go
      through `_fail(code)` so their snapshot knows the code (e.g. `not_checked` from Remove/Clean up/Boot now comes
      with Check). Both lists pinned against en.json by tests/test_analog_dead_end_172.py.
- [x] 2a-2d P1 question in the window, keep gate with consent. `Session.run_session`: kinds picture/web360/play360
      hitting 'keep' answer `analog_pause` with `ANALOG_PAUSE_TEXT` (= tg_coexist TEXTS['P1'], pinned); shell.html
      `analogPause` (next to the DJI Assistant question, in `ggl.act`, so every Start button) asks it with
      Continue/Cancel; Continue -> new contract method `home.pause_analog(consent)` -> `Session.allow_pause` (one start,
      within 120 s, used up by the next run_session whatever answers it) -> the same start again. The session thread runs
      under `analog.pause_consent`, so the launcher's own gate in main() lets the Keep fact through; `ask_pause` returns
      True only with `events.pause_ok` (logged), else no + no_dialog (P1_win) as before. keep_gate(pause_ok): unreadable
      facts, try_up, power-cycle facts still refuse. Console unchanged (no thread consent). i18n: py.stream.analog_pause,
      shell.pause_analog_{title,yes,no,left} in en + fr hu pl ru tr uk zh-Hans (my translations); community files
      (cs de id it nl pt-BR) fall back to English. Existing tests changed to the new behaviour: test_stream_gate_order
      (keep -> analog_pause), test_analog_wiring (no Remove text), test_gui_contract (pause_analog).
- [x] 3 tests + NEG + gates G1-G6. New: tests/test_analog_dead_end_172.py (55), tests/test_gui_keep_screen_172.py (11).
      NEG on ef25559: dead_end 20 failed / 35 passed (the passing ones are A2 rows that ask nothing), keep_screen 10
      failed / 1 passed: NEG OK both. Gates on 4b92bdb (log U:/Temp/goggles-video/main-pc/gates-172-keep-screen.log,
      with SHRAMKO_GOGGLES_BRIDGE of this worktree): 7 of 7 PASS, G4 7246 passed, 56 skipped (41 min).
      `skips_vs_base.sh` could not parse that log ("0 pytest summary lines"): skip reasons not compared.
- [x] Lead 38 item 5 (device safety): `restore_needed(verb, read)` (end: temporary_until_power_off or our leftovers;
      remove: INSTALLED, firmware_changed or our leftovers; boot-off: on_at_power_on); `retry_restore` runs the verb only
      then, else clears not_restored + restore_verb (other facts stay) and answers ok; Check first also when the read is
      older than the not_restored fact (`_read_seq <= _nr_seq`, `_mark_read()` in check and `_absorb`).
- [x] Lead 38 item 7: `stop()` with nothing in the runner -> `_stop_left_try()`: no ok read or older than
      READ_FRESH_S (60 s) -> Check first (`_check_first`); `try_left_up(read)` (ok, ours, temporary_until_power_off or
      leftovers) -> `_act('end')` (all write-verb gates); else nothing_runs (its row shows Check, 1c).
      Tests tests/test_analog_restore_needed_172.py (60): NEG on ef25559 59 failed / 1 passed (the passing one: a
      foreign Temporary is never ended, true on old code too) = NEG OK. All tests/test_analog_*.py + touched window
      tests: 586 passed. Gates NOT re-run after items 5 and 7.

Left for the next worker, in the lead's order (8, 1, 2, 6), then gates G1-G6 again (G4 takes ~41 min: commit first):
- [x] Item 8 as CHANGED by the lead (analog lead: in v0.5.4 only install/try/resume refuse not_ours; end, remove,
      boot-off never check ours; no owning-package field -> NO probe, NO owner search). gui/analog.py: `cli_ours(fin)`
      -> read fields `ours_pkg`, `ours_reason` (top level or result; None when left out); read['ours'] = gl- label OR
      'older_ours' (so item 7 Stop and item 5 restore still act on an earlier version's Try/leftovers/install);
      'other_tinkerglass' -> read['foreign'] (foreign row) and the write gate's status refuses every verb `foreign`;
      `older_version_on(read)` (ours_pkg False + older_ours): `_act` refuses try/install with `not_ours` before
      anything is sent, the write gate's fresh status does too; new row `older_ours` (primary Remove, no Start/Install;
      the Temporary keeps 'running'/Stop, Keep keeps the installed/update rows, Update = remove then install stays);
      `not_ours` in NO_CHECK_CODES; a CLI `not_ours` answer: try/install = refused (facts put back whatever the exit
      code), a restore verb = never the not_restored row (state error, a refused remove clears `unfinished`);
      `_absorb` takes ours words from a verb's read-back, a restored end/remove without them drops 'older_ours'.
      i18n `analog.row.older_ours`, `analog.code.not_ours` in en + fr hu pl ru tr uk zh-Hans (my drafts).
      The panel has no `resume` verb (VERBS): nothing to gate there. Test tests/test_analog_older_ours_172.py (27).
- [x] Item 1 (P1_win in the window = main case: Keep put on by another laptop), worker 172-b, branch fix/172-b.
      gui/stream.py: `WindowHooks.ask_pause` without the yes marks `events.end_code = ANALOG_PAUSE_CODE` (only kinds
      PAUSE_KINDS); `Session._ended` turns that end into clean=True, text ANALOG_PAUSE_TEXT (never P1_win/--cli), no
      'error' status, session_end/status `code` 'analog_pause', and keeps `_pause_redo = (kind, last_options)` when the
      start answered ok (checks passed or the page has its answer); an end before that answer is answered by
      run_session itself as fail('analog_pause') (one question, no code on session_end, page analogPause + again()).
      `allow_pause(True)` with a redo arms the yes and runs `run_session(*redo)` -> its result + armed, restarted;
      Cancel, any new run_session and a Stop (`_stop` drops the code) forget it. run_session refuses `--pause-analog`
      (and `--pause-analog=`) in window options and drops an armed yes. shell.html: second `ggl.on('session_end')`
      next to the lastError one: code 'analog_pause' -> askUser (analogPause's keys) -> `api.home.pause_analog(yes ===
      true)`; Cancel -> barMsg(shell.pause_analog_left); failed restart -> barMsg(c.error.text). No new i18n key.
      jsapi: EVENTS session_end documents `code`; HomeApi.pause_analog documents the restart.
      Test tests/test_gui_p1_restart_172b.py (13, fake core: P1 no -> (1, TEXTS['P1_win'])): NEG on ef25559 13 failed
      = NEG OK (on d38bfaf 12 failed / 1 passed: the uninstall kind keeps today's end, true before too).
- [x] Item 2 (console), worker 172-b: shramko_goggles_link.py `analog_gate(bus=None, pause_ok=False)` (only a True
      yes -> `pc_screen_gate(bus, pause_ok=True)`) and `start_gate(argv)` (bus from --goggles, yes = PAUSE_ANALOG_FLAG
      in argv), used at the review 7f call site in main(). Console 'keep' text without the flag unchanged.
      Test tests/test_console_pause_gate_172b.py (4, panel-state.json Keep fact, ACTIVE None): flag -> None, no flag ->
      'keep', try_up -> after_try, power-cycle -> power_cycle, unreadable -> analog_busy. NEG on ef25559 4 failed = OK.
      Run (one command): tests/test_stream*, test_gui_* (incl. contract, keep_screen_172, p1_restart_172b),
      test_analog_wiring*, the new console test, test_analog_keep_per_goggles, test_goggles3_hand_over,
      test_bridge_goggles2: 1116 passed, 6 skipped. Gates not run (lead).
      Follow-up (lead 38): console ANALOG_GATE_TEXTS['keep'] (no flag) now names the way forward ("run the same
      command again with --pause-analog: Analog FPV pauses until you switch the goggles off, then comes back by
      itself"), no Remove; after_try/power_cycle texts unchanged. Test test_the_keep_refusal_names_the_way_forward_not_
      remove (5 in the file pass); NEG on ef25559 1 failed = OK. tests/test_analog_texts_1412b.py pinned the old console
      words: its keep line now checks the flag and no Remove (10 passed with the new file). Still saying "PC screen does not work / press Remove"
      (not changed): gui/stream.py ANALOG_KEEP_TEXT = py.stream.analog_keep (en + 14 language files, pinned by
      tests/test_analog_texts_1412b.py), now reached only by non-PC-screen kinds (bridge, uninstall, restore_usb,
      n3_report) because PAUSE_KINDS answer analog_pause; gui/analog.py: none found (grep "press Remove", "does not
      work with it yet", analog_keep); shell.html analog.keep_fw "press Remove here first" is the firmware-update
      advice, correct as is; docs/releases/1.7.1.md lines 45, 49 describe 1.7.1 (history).
- [x] Item 6 (e3t Goggles 3 by charger boot shown as other_dji). Only gui/analog.py (no goggles_usb / device_profiles
      change). `usb_census` -> new field `asks` (`_asks_model`): the only vendor-2CA3 device on USB, name e3t-*, not
      g3/tinkerglass, and in stock mode exactly device_profiles.asks_model (winpnp.dji_devices layout); in ADB mode the
      name alone (needed: after the reach the device comes back in ADB mode and the status run's `_adb_devices`, the
      D15 look after the read and the write gate must still see the same goggles; there the getprop model gate of
      identity() decides, no USB packet). `usb_facts` -> usb goggles3 + `asks` for it (no row or its row chosen).
      Row `goggles3_asks` before Check (primary check, in CHECK_ROWS; text: the model is asked first, nothing sent
      before the press). `_reach_chosen`: candidate in stock mode -> `ask_model(bus)` under `pinned(bus)` (new
      injectable, default `_default_ask_model` = goggles_usb.Goggles.open(bus_name) on the asks path + detect(), model
      code from the links' identity answers; off the asks path or in ADB mode it sends nothing) BEFORE the reach;
      'zv902' -> the reach (launcher's own path, which asks again: ask_every_open) -> identity() e3t_zv902 gate;
      zv900/zv901/zv300 -> read why `not_goggles3` -> row `other_goggles` with the model name, nothing else sent;
      silence/no driver -> `model_unread` (not_read row, Check). Candidate in ADB mode: no ask, no reach.
      i18n `analog.row.goggles3_asks` en + 7 (drafts). Test tests/test_analog_e3t_172.py (19).
- [x] NEG on ef25559 for both new files together: 41 failed / 5 passed = NEG OK (the 5: item 8's "ours as before"
      control and item 6's four "never a candidate / never asked" safety cases, true on old code too). One command
      `pytest tests/test_analog_*.py tests/test_i18n_all_keys.py tests/test_gui_i18n.py tests/test_gui_u166_analog.py`:
      636 passed, 1 failed (test_inline_english_table_equals_en_json: shell.html sync, see Requests). Also
      test_171_multi_panel_adv.py + test_gui_adversary.py: 10 passed. Gates G1-G6 NOT run (lead, after the merge).
      Not verified (no goggles): the e3t name and layout of a charger-booted Goggles 3 in ADB mode (assumed: same
      e3t-<SN> name, as the bench Integra in tests/test_analog_multi_goggles.py E3T_ADB); that the launcher's
      reach_service_mode raises service mode on an asked e3t device after ZV902 (goggles_usb code read, not run);
      v0.5.4's real status JSON (field names `ours`/`ours_reason` as the lead wrote them); the page's rendering of the
      new rows `older_ours`, `goggles3_asks` (generic `analog.row.<row>` text, shell.html not touched).

Requests to the lead (worker 2, items 8 and 6):
- After merging: run `python scripts/sync_shell_i18n.py` (en.json got new analog.* keys; shell.html carries an inline
  copy, not my file). Until then tests/test_gui_i18n.py::test_inline_english_table_equals_en_json fails in this
  worktree (the only failure of the analog + i18n run).
- Item 8: the panel has no `resume` verb; if the page offers Keep's Resume through boot-on, v0.5.4 (per the analog
  lead) does not refuse boot-on, so nothing is gated there. Translations of the 3 new keys are my drafts.
- Item 6: the console/stream path is unchanged; facts of e3t-<SN> and Goggles3-<SN> share one key (bus_key reads the
  unit serial), so Keep/power-cycle facts follow the goggles across both names.

For the lead (decisions, not done here):
- Contract change: new JS method `home.pause_analog(consent)` (gui/jsapi.py HomeApi, tests/test_gui_contract.py).
- P1 in English says "Analog FPV (Permanent)"; the window calls that mode Keep. Kept the P1 words as the plan says.
- Goggles with Permanent this PC's panel never saw (no Keep fact): deploy still asks P1 through ask_pause, the window
  answers no, the person gets P1_win, whose text says "The window cannot pause it yet ... --cli --pause-analog"
  (orchestrator/tg_coexist.py, not my file). Needs either a P1_win text change or a session_end code the page turns
  into the P1 question + restart.
- 1b clears not_restored on a stock read of any goggles with a known key (the fact is PC-wide, not per goggles); the
  per-goggles Keep / power-cycle facts of the goggles that failed still hold the PC screen.
- Console: `--cli --pause-analog` still meets the panel's 'keep' gate before deploy (2d: unchanged).

### 172-c review round (worker 172-c, branch fix/172-c from b94b2b8; reports U:/Temp/goggles-video/g8-172/review)
- [x] 1 BLOCKER B1 (review.md): the not_restored fact now carries `restore_on` (RESTORE_ON = goggles_key of the bus
      name the verb ran on, `_run_key`). `retry_restore`: USB list first (no adb): other goggles (another key, or a bus
      name without a unit serial) -> `restore_other` (nothing sent, not even a status; nothing cleared; text says the
      restore belongs to other goggles + Check); a read of other goggles after the Check first -> the same. Row
      `not_restored_other` (primary Check, in CHECK_ROWS) while no read of these goggles; after their Check their own
      row (no loop). A fact without a key (1.7.1, or no unit serial) = unknown goggles: always the Check first; the verb
      only when that fresh read needs it AND it is not a Keep install (`restore_needed_unknown`: Temporary or leftovers
      only; a remove/boot-off on Keep is never sent, the installed row offers the person's own Remove), else the fact
      ends. `_note_stock` clears not_restored only when restore_on == the read's key; a restored verb in `_finished`
      clears it only when restore_on is unknown or == ran_on. i18n analog.row.not_restored_other,
      analog.code.restore_other (en + 7 drafts). Existing keyless tests fixed (restore_needed_172 line 60, dead_end
      stock-check test: fact saved with the World's key). Tests tests/test_analog_review_172c.py (9 for B1).
      NEG b94b2b8: 8 failed / 1 passed = NEG OK; on 46b6592: 7 failed / 2 passed (1.7.1 never sent `remove` to B:
      the keyless probe fails there only at the row check, the not_restored row stays).
      Known, not done: `unfinished` (Remove row) is PC-wide without a key too; the user's own Remove on the
      `unfinished` row of other goggles is the person's press, but its text may be about other goggles.
- [x] 2 MAJOR M1 (adversary.md) = review m2: `_spawn_checked(..., gate)` judges end / remove / boot-off on the read its
      own fresh `status` gives (`_status_read`, the Check's read code moved out of `_read_goggles`): gate 'restore'
      restore_needed, 'restore_unknown' restore_needed_unknown, 'stop_left' try_left_up, 'update' installed, else the
      person's own button `meaningful_now` (End: Temporary or our leftovers; Remove: installed, firmware_changed,
      leftovers, or `held` = unfinished / a fact of these goggles (the D2 way out stays); boot-off: on_at_power_on).
      Refused -> `not_needed` (NO_CHECK_CODES, state idle), nothing sent, `_take_fresh`: that status is the read (+ the
      Check's _note_keep/_note_stock/_note_seen), a restore gate ends not_restored. `_look_usb` drops an ok read when the
      goggles left USB or other goggles are there (not while a run, a Try session or an Update's wait owns it).
      i18n analog.code.not_needed (en + 7 drafts). Existing tests changed to the new rule: older_ours_172 (retry fact
      with the key; Stop: status turns stock after the press), adversary_7j D2 (Remove on stock B is now refused: B
      has our leftovers by the press), guard_fresh_7r (after a replug the row is goggles3/Check, D19's kept guard row
      came from the read that is now dropped), keep_per_goggles console test (pinned 'press Remove', failed on b94b2b8
      already: now the --pause-analog flag). Tests: +6 in test_analog_review_172c.py (the adversary's 3 copied).
      NEG b94b2b8 whole file: 14 failed / 1 passed = NEG OK. Probes on this head: adv_tests 3 passed, reviewer's
      tmp/test_review_other_goggles.py 2 passed. tests/test_analog_*.py + i18n: 645 passed.
- [x] 3 minors. (a) m1: `outside_temporary(read)` (ok Temporary, foreign or ours False) -> row `running_outside` (no
      Stop, no Check: "started outside this program ... ends when you switch the goggles off"); Stop on it (stale page)
      -> `started_outside` (NO_CHECK_CODES), nothing sent. (b) m3: gui/stream.py run_session: a 'keep' gate asks P1
      only when the gate with the yes is None; else that gate's refusal and text now (after_try / power_cycle; the
      panel itself already answered after_try first, the no-panel file path did not). (c) m4: console start_gate with
      --pause-analog turns a remaining 'keep' (only facts that cannot be read) into 'facts_unreadable', text
      ANALOG_GATE_TEXTS['facts_unreadable'] (no flag; start from the window). (d) m5: `_ended` of a P1 end uses
      ANALOG_PAUSE_END_TEXT (statement, py.stream.analog_pause_end); the dialog keeps the question. i18n:
      analog.row.running_outside, analog.code.started_outside, py.stream.analog_pause_end (en + 7 drafts). Tests changed:
      restore_needed_172 foreign Stop -> started_outside; p1_restart_172b end text -> ANALOG_PAUSE_END_TEXT.
      New file now 23 tests; NEG b94b2b8 (analog.py, stream.py, launcher, 8 i18n files swapped): 21 failed / 2 passed
      = NEG OK (the 2: our own Temporary keeps Stop, and one B1 control true on old code).
      Known, left: m6 (a P1 restart of a web360 session skips GogglesApi.watch_web360's DeoVR count / time watch /
      hint: `_pause_redo` keeps (kind, options), not the GogglesApi call). Window with unreadable facts + the yes now
      refuses up front, but with ANALOG_KEEP_TEXT ("press Remove"), not a facts text (m4's window half, rare: needs
      ACTIVE None or a broken keep list).
- [x] 4 rule R `tgd status` parser (tg_coexist.status_ram, ef25559) against real answers. No raw adb stdout of `tgd status`
      is captured in g8-171/g8-172 logs (grep 'tgd status' finds only a lead note). Found instead: the analog CLI
      v0.5.2 run.log files of live G8 run 1214b (14.12.2026, tgd 0.3.0-dev-f5042f0) print tgd's status answer as their
      `tgd` object: copied to tests/fixtures/tgd/status_live_ram_false.json (status run) and status_live_ram_true.json
      (try run), 23 keys each, `ram` at the top level beside nested objects (session, usb, build, battery), no serials.
      Test tests/test_tg_status_ram_live_172c.py (12: one line, CRLF, pretty, noise before/after, ok:false, ram not a
      bool, cut answer). NEG on ef25559^ (33f7de2, the old key=value regex): 11 failed / 1 passed = NEG OK (on b94b2b8
      it passes by design: this checks the merged parser). Not verified: the raw stdout form of `tgd status` over adb
      (one line or pretty, extra lines) - the lead checks it live in G8.
- [x] Done run fix: the first Done run (2 failed / 1584 passed / 2 skipped) found (1) m1's outside row on this panel's
      own Try (the read's `ours` came from the Check before the Try, no label): `_absorb` of a done `try` now sets
      ours True / foreign False (test extended); (2) test_stream_gate_order's `_analog_gate` fake took no `pause_ok`
      (fake now answers the yes like keep_gate: Keep passes, other gates stay).
- [x] Done on 944b92e: `pytest -q -p no:cacheprovider tests/test_analog_*.py tests/test_gui_*.py tests/test_stream*.py
      tests/test_console_pause_gate_172b.py tests/test_i18n_all_keys.py tests/test_tg_status_ram_live_172c.py`:
      1586 passed, 2 skipped (3:46). NEG b94b2b8 tests/test_analog_review_172c.py (23): 21 failed / 2 passed = NEG OK.
      Probes on 944b92e: adversary adv_tests 3 passed, reviewer tmp/test_review_other_goggles.py 2 passed.
      Not run (lead): gates G1-G6, the full suite, push. Not verified live: the new rows' look in the page
      (generic analog.row.<row> text, shell.html only synced), the 7 translations (drafts).

- [x] Round-2 fix (on fix/172-c after 19dce3d): M-A running_outside row now has Check as primary (CHECK_ROWS, en text ends
      "then press Check my goggles.", 7 translations drafted, sync_shell_i18n run); restore_needed_unknown never ends a Temporary
      that is not ours (keyless fact). Known, not fixed (round2 minors 2-4): text of not_restored_other in the no-bus-name layout,
      keyless fact ends on any goggles' restore verb vs stock Check, M1 comment wording. test_analog_facts_1412b's keyless End
      test now models our own labelled Temporary. Not verified: whether the real status carries `label`.
- [x] N3 window lane merged (wip/172-n3-window, reviewed SHIP ea180ab). gui/home.py: ONE N3 path, the lane's
      `code == N3_CODE` -> ('ready', py.home.n3, 'DJI Goggles N3', 'n3', {'risk': True}) placed where 1.7.1's
      'nogoggles'/'found' N3 return was (removed with N3_TEXT; zv300 is the only support='no' profile and dispatch still
      refuses it before any packet); e3t/bridge/Integra paths unchanged. host.py START_METHODS keeps 'home.close_assistant'
      and 'goggles.n3_stream'. en.json: HEAD's keys + lane's py.home.n3 and 6 goggles.n3 keys; py.home.n3 and the 6 keys
      drafted in fr hu pl ru tr uk zh-Hans (no placeholders, as the code passes none), py.home.n3 deleted from cs de id it
      nl pt-BR; shell.html table regenerated. First screen (nogoggles {experimental}) left as is: zv300 stays support='no',
      the lane's design and tests do not ask to list the N3 there. Merge fixes: tests/test_gui_integra_home.py and
      tests/test_first_screen_models.py take the lane's N3 assertion; orchestrator/n3_firmware.py `_issue` is an f-string
      (its '%s/issues' tripped test_analog_package's device tmp-name sweep). Left for the lead (lane defect: the lane tip pins the
      same sentence against the same doc; not run there, not fixed here): tests/test_gui_168_building.py::test_the_n3_button_has_its_page_and_the_page_promises_nothing
      pins the 1.6.8 page; the lane's rewritten docs/n3-firmware.md lacks "not supported in the released version",
      the two firmware table rows, and has "officially supported", "works", "ADB". Translations are drafts.

## Cost notes
- 172 worker 1: most turns went to finding where the window's start, the launcher's own gate and the page's question
  live (stream.py, shramko_goggles_link.analog_gate, shell.html assistantOpen) and to four lead items arriving
  mid-stage; G4 alone is 41 min. Cheaper: a map row for "PC screen gate: window run_session -> launcher analog_gate ->
  gui/analog.pc_screen_gate" and lead items batched before the worker starts.
- 172 worker 2 (items 8, 6): most turns went to reading gui/analog.py's read/act/finish paths and the test World
  fakes (FakePopen per-verb script, FakeAdb online in "stock") and to item 8 being redesigned mid-stage (probe ->
  no probe) after reading for the first design. Cheaper: the analog lead's CLI answer before the item is written, and
  a map row "analog panel: usb_census/usb_facts -> _reach_chosen -> identity -> _read_goggles -> _spawn_checked ->
  _finished; tests World in tests/test_analog_read.py, fake CLI in tests/test_analog_runner.py".
- 172 worker b (items 1, 2): most turns went to reading the session start/end paths in stream.py and one timing
  fix (a fake core ends before run_session answers: decide by checks-passed, not by who takes the lock first).
  Cheaper: the Status design already named every function; a map row for the session end path would save two reads.
- 172 worker b follow-up: one extra turn because test_analog_texts_1412b pinned the old console words; grep tests for
  the exact old sentence before changing a user text.
- 172-c (review round): most turns went to existing tests that pinned the old behaviour (keyless not_restored facts,
  Remove on stock goggles, D19's kept guard row, a console text that already failed on b94b2b8) and to a conflict
  between the lead's keyless rule and the reviewer's probe (resolved: a keyless fact never removes a Keep install).
  Cheaper: the brief naming which existing tests pin a behaviour it changes, and the probe tests checked against the
  brief's own rules before the worker starts.
- docs worker: the 1.7.1 diffs were 54 KB (read by slice); a community test failed until tools/community/build_feed.py regenerated gui/ui/community/snapshot.json after CONTRIBUTORS.md edits; run it right after editing.
- 172 round-2 fix: the one old test (keyless End, label None) broke because the harness status has no label; the fake status is a fixed dict, so a status that changes after `end` needed a polling hack. Cheaper: a callable/sequence option for script statuses.
- n3-window merge: most turns went to tests outside the named conflicts (test_first_screen_models pinned 1.7.1's N3 line,
  test_analog_package's tmp sweep caught the lane's '%s/issues', test_gui_168_building fails on the lane itself) and
  to 7x7 draft strings for the maintained locales (test_i18n_all_keys, newer than the lane). Cheaper: run the lane's
  branch against train's test set before the merge brief, and list the maintained-locale keys a lane adds.
