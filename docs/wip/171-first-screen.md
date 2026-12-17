```
RESUME-FIRST: before anything run `git log b5b3a90..HEAD --oneline`, `git status --short` and read
"## Status" in docs/wip/171-first-screen.md. If work exists, you are continuing it: never redo committed steps or
re-run checks that passed for unchanged inputs; uncommitted files are your predecessor's work in progress —
inspect the diff, finish or revert it, commit first. CHECKPOINTS: commit after every finished step and
update the Status checklist in the same commit; commit before any run longer than 2 minutes.
```

```
COST: every reply re-reads your whole context. Start from the lane status file and docs/agent-map.md.
Read a file by the needed slice, once; keep
command output under 3k tokens (tail, counts, logs to a file). Write files with the Write tool, never a
heredoc. Negative control in one command: neg_control.py --repo R --ref OLD --files F -- <test>.
Before returning add one line to "## Cost notes": what took the most turns, what would make it cheaper.
```

# Train 1.7.1, lane `first-screen`: the first screen names every supported model

Goal, the owner's words (13.12.2026, translated): "Why, when I open the program, does it tell me to connect the
Goggles 3, if it already works with many other goggles?"

Spec: `docs/wip/train-plan/171-analog-panel.md`, part B (what is wrong, where, the table of lines per USB state).
Base: `b5b3a90` (written by the lead in Status 0). Branch `lane/171-first-screen`. This lane merges before the analog
lane: both edit `gui/ui/i18n/en.json`.

## Files this lane owns

- `orchestrator/device_profiles.py`: a new `support` field per Profile (`'supported'` | `'experimental'` | `'no'`) and
  `supported_sentence(lang_template)` built from PROFILES. Integra `support='supported'`, Goggles 2 `'experimental'`,
  N3 `'no'`, Goggles 3 `'supported'`. The existing `supported` flag and `dispatch` keep their behaviour: before
  touching `supported=False` of zv901, find every reader of it (`grep -rn "\.supported\b"`) and write in Status what it
  gates. If it gates a code path, leave it and add `support` beside it; no behaviour change in this lane.
- `gui/home.py` (`NOGOGGLES_TEXT`, the N3 line), `gui/ui/screens/home.html` (the plug line), the console
  `SUPPORTED_TEXT` use in `shramko_goggles_link.py` (2 lines only).
- Keys `py.home.nogoggles`, `home.plug_the_dji_goggles_3_into`, `faq.dji_goggles_3_goggles_2_and` and the N3 key in all 8
  files `gui/ui/i18n/*.json`: a template with `{supported}` and `{experimental}`; model names are not translated. The
  other 7 languages: translate the new template by the meaning of the English line; keep each file's style.
- Tests: new `tests/test_first_screen_models.py`.

Not this lane: head-tracking, `video360.*`, `picture.*_g3` and analog texts (they are right: those features are
Goggles 3 only); the analog panel.

## Stages

1. **Code and English** (by spec). `support`, `supported_sentence()`, home texts, console text. Done: the tests below pass.
2. **Locales** (by spec). The 3 keys plus the N3 key in 8 files. Done: the i18n guard tests pass; no file has a
   first-screen key with "Goggles 3" alone.
3. **Review** (one independent agent, `code-review` on the lane diff). `SHIP`/`HOLD` first line. No goggles-safety
   adversary needed unless the diff touches `dispatch`, USB, adb or service mode (then it does).

## Tests without goggles

- The sentence is built from PROFILES: add a fake profile in the test, the sentence names it; remove Integra's
  `support`, the test fails.
- A first-screen key in any of the 8 files that names only "Goggles 3" fails the test (NEG: the 1.7.0 files fail it).
- Home with nothing on USB shows the new line; with a fake N3 on USB shows "found, not supported yet, nothing was sent"
  and no Start; with a fake Integra shows "DJI Goggles Integra connected." as today.
- `dispatch` results for zv902, zv901, zv900, zv300 are unchanged (table test against the base).
- NEG control of the new test file against `b5b3a90`: `neg_control.py` prints `NEG OK`.

## Live check

None needed on goggles (texts only). The lead looks at the first screen of the built exe with nothing on USB and with
the Integra on USB, screenshot each, in the G8 report of the train.

## Status

- [x] 0. Lead: base `b5b3a90` (main, 1.7.0) on branch train-171
- [x] 1. Code and English, tests (tests/test_first_screen_models.py; NEG OK against b5b3a90 on the 3 source files)
  - `.supported` has one reader: gui/goggles.py:262 (the Goggles screen row flag). Left as is; `support` sits beside it.
  - Stage 2 must: translate keys `py.home.nogoggles`, `home.plug_the_dji_goggles_3_into` (templates with
    `{supported}` and `{experimental}`; the joiner is " and " in English, `supported_sentence(t, joiner)` takes the
    language's "and"; home.nogoggles_text() passes the default for now), new key `py.home.n3` ("{name} found. ..."),
    and `faq.dji_goggles_3_goggles_2_and` (a literal sentence with model names, no placeholders; the test checks the
    English one equals the PROFILES sentence). Until then 7 locale tests (test_first_screen_models locale guard,
    test_gui_i18n valid-file) fail: expected, they are the stage 2 guard.
  - Not done: the "unknown DJI device" line from the spec (verdict unknown still shows 'ready' with the bus name).
  - Edited outside lane: tests/test_gui_bridge_gate.py:46 only to add the 'Virtual Flight' check (line 46 keeps 'Integra' not in text, as in b5b3a90).
- [x] 2. Eight locales, i18n guard tests (7 files translated; new keys py.home.joiner (the language's "and", used by home.nogoggles_text) and py.home.n3 in all; shell.html inline table synced)
- [x] 2b. Review fixes (1 blocker, 1 major, 4 minor)
  - blocker: SUPPORTED_TEXT is again the 1.4.0 console text (test_n3_report passes); the window uses supported_sentence().
  - major: refuse_service_mode for zv900/zv901 now names the way in (Goggles screen button / BRIDGE_FLAG), no "works with"; stale `why` of zv901 and zv900 replaced; tests added.
  - minor: N3 payload carries 'found' (4th tuple item): Home hides "Looking for them...", DeviceWatch clears Goggles 2 marks only when not found (test_gui_integra_home len check edited). Static key home.plug_the_dji_goggles_3_into has no placeholders now (8 files + shell.html). No-op replace removed.
  - Deferred: the Goggles 2 line "DJI Goggles 2 connected (experimental)." and the unknown-DJI line: Goggles 2 shows BRIDGE_HINT, the text of the consent box (safety text, pinned by tests); not changed in this lane.
- [x] 2c. Review-2 minors: `why` of zv901/zv900 true on every platform (+Mac reader test); refuse_service_mode bridge branch shares bridge_way_lines() with not_goggles3_text (risk clause + Virtual Flight); with BRIDGE_FLAG it says unplug/replug; gui_bridge_gate:46 restored
- [x] 2d. Review-3 (HOLD, 2 major, 2 minor) fixed:
  - M1: refuse_service_mode / not_goggles3_text take `bridge_run` (default False), never read sys.argv. New
    `bridge_run_of(argv)` = main()'s old expression; main, bridge_path (not_goggles3_text) and stream_rounds use it on
    the argv main() received (window: its options). reach_service_mode(adb, first, bridge_run=False) passes it on;
    stream_rounds adds the kwarg only on a bridge run (`bridge_kw`), so the 15 test files that fake
    reach_service_mode(adb, first=...) stay as they are.
  - M2: hand-over ZV902 -> ZV901/ZV900 gets the bridge refusal (flagged, as main passes bridge_run True); test updated.
  - m1: bridge_way_lines(True) "The goggles did not show up as Goggles 2 / Integra on USB this time: unplug them, plug
    them in again and start again." m2: Windows bridge refusal ends with "Progress: <ROADMAP>"; `why` of zv900/zv901
    has no model name (Mac prints it after the name; Mac test checks the name once).
  - Red test of this lane fixed: test_web360_fixd6c_launcher_gates fake device_profiles had no `code`/`bridge_codes`
    (red since a49e809, green on b5b3a90).
- [x] 3. Review `SHIP` (e3t round 2 on 81352f9: both majors fixed; NEG OK fix tests vs 205f508 (8 failed), window vs eb23ce6 (12 failed); 111 test files that grep the changed names 2247 passed 4 skipped, mac-app 48 passed 1 skipped). Open: live check G-e3t, proofreading of 7 locales, 360 tab on WinUSB e3t not looked at.
- [~] 4. e3t Goggles 3 (field bug, base 22e09bd): console path, tests, NEG OK done (commit: see `git log --grep "e3t Goggles 3: console"`);
  the window part is NOT done (next worker: section "e3t Goggles 3", "Left").
  - Review of 22e09bd..94a2625 (review + goggles-safety adversary): HOLD. Safety holds (00/ff only before a strict ZV902,
    no driver setup, one present DJI device only, no Integra service mode). Fix: ZV902 + failed handshake gives the
    'no answer' text "Only the identity request was sent" (false: handshake went out; red test
    tests/test_e3t_goggles3_review.py); window part not done (Home still "Integra connected"); first line of the e3t
    refusal still says "identified as Goggles 2 / Integra by its USB layout"; --selfcheck still prints e3t as "not Goggles 3".
  - [x] 4a. Review e3t fixes, console (base of the fix 205f508): M1 detect() returns `handshake_sent`; an asked e3t
    with ZV902 + no usable handshake gets `not_goggles3_text(..., 'no handshake')` ("answered ... as a DJI Goggles 3
    (ZV902). The Goggles 3 handshake was sent next ..."), log "answered ZV902; no usable answer to the Goggles 3
    handshake"; refused, not the silent wait (the reviewer's test pins one handshake). m1 unread first line "its USB name
    and layout do not say whether it is a Goggles 3 or a Goggles Integra", with the flag no "did not show up as
    Goggles 2 / Integra". m2 --selfcheck: asks_model -> "model unknown (identity request only)", not refused.
    Adversary: `if not hand_over.accept(dev): raise Fatal`. Tests tests/test_e3t_goggles3_fix.py (+ review test green);
    NEG OK against 205f508 (8 failed on old code); 51 test files that grep the changed names + mac gl_session: 863 passed.
  - [x] 4b. Window part (review e3t M2), from the scratchpad patch: gui/home.py `e3t_on_usb` (DJI driver -> 'ready' +
    path 'bridge'; WinUSB -> 'ready', receiver Start; no driver -> 'nogoggles' + 'found'), gui/goggles.py `E3T_MODEL`
    row; keys py.home.e3t, py.home.e3t_nodriver in 8 locales + scripts/sync_shell_i18n.py (venv313 python: the system
    python is too old for it). Fixture: tests/test_gui_u161_integra.py `_home` and the ready-line test also fake
    winpnp.usb_nodes (Home counts DJI devices for the e3t); its Integra row/device asserts now E3T_MODEL / E3T_DEVICE.
    Tests tests/test_e3t_window.py, NEG OK against eb23ce6 (12 failed on old code). 59 test files that grep the
    changed GUI names (goggles_on_usb, device_rows, *_MODEL/_DEVICE, listing_payload, i18n, shell.html, list_goggles):
    1435 passed, 2 skipped. All review findings of 22e09bd..94a2625 fixed (2 major, 2 minor, adversary guard).
    For the lead: on WinUSB the e3t has no 'bridge' path, so the 360 tab may start the Goggles 3 360 session on what
    may be an Integra (the console path asks first and refuses it, safe; UX not checked). Next: step 3, review.

## e3t Goggles 3

Field finding 13.12 (lead's analog notes, "Field finding"): a Goggles 3 switched on by charging (tgd "bootmode 1 is not a
normal boot") showed as `e3t-<serial>` with the layout it has as `Goggles3-<serial>` (MI_00 usbrndis6, MI_02 USBSTOR,
MI_03..07 libusb0_device); 1.7.0 refused it as "Goggles 2 / Integra by its USB layout". The Integra shows as e3t too.

Design (done for the console, `reach_service_mode` without the bridge flag):
- `device_profiles.asks_model(dev, devices)`: exactly one DJI device (2ca3:0020), code None, verdict `not_zv902`, bus
  name prefix `e3t`, layout exactly `SHARED_LAYOUT` {0 rndis, 2 storage, 3..7 bulk}. `driver_bound(nodes)`: MI_04 on
  libusb0* or WinUSB, problem 0.
- `goggles_usb.Goggles.open`: such a device is opened as unknown with `ask_every_open` (strict first-answer rule of the
  hand-over); no bound driver, or `_open_windows` NoDriver -> `NotGoggles3(unread='no driver')` before any USB access,
  never a driver setup. `g.asked`, `g.pnp_device` set.
- What is sent: only the identity request 00/ff (device-safety rule 2: a node not known as zv902 gets at most 00/ff;
  the deploy's own `_classify` request), then the Goggles 3 handshake only after ZV902.
- Launcher after `detect()`: other model -> `refuse_service_mode` (named by its answer); no answer / no handshake ->
  `not_goggles3_text(..., unread='no answer')` = today's text with "Only the identity request was sent" + `E3T_CHARGING_LINE`
  ("can show on USB like this ... switch them on with the power button and run this program again"); ZV902 + handshake
  -> `hand_over.accept(dev)`: from then on exactly the hand-over rules (asked at every open, no driver this session).
- With the bridge flag nothing changed: the bridge asks first and hands ZV902 over (test kept).
- Old tests that pinned "e3t without the flag is refused, nothing sent" now use a driverless MI_04 (still refused):
  test_goggles3_hand_over (3 tests), test_libusb0_device (1).

Left (window, not committed; a patch of my attempt is in the session scratchpad, may be gone, design below is enough):
- Home (`gui/home.py goggles_on_usb`) still says "DJI Goggles Integra connected." for the e3t; Goggles screen row
  (`gui/goggles.py device_rows`) still `BRIDGE_MODEL`. Wanted: one e3t + SHARED_LAYOUT -> "a Goggles 3 or a Goggles
  Integra, the USB name does not say which; Start asks the model first"; DJI driver -> path 'bridge' (asks, hands ZV902
  over); WinUSB -> receiver Start (console path asks); no driver -> 'nogoggles' + 'found', no Start, careful line.
  Keys `py.home.e3t`, `py.home.e3t_nodriver` in 8 locales + `python scripts/sync_shell_i18n.py`.
- Trap: counting DJI devices with a second `winpnp.dji_devices()` call reads the real bus in tests that fake only
  `list_goggles` (conftest REAL-USB-BUS-READ: 9 tests in test_gui_u161_integra, _quality_b2, _r1, _r2,
  test_u161_quality_b2_adversary_r1). Those fixtures (e3t + full layout, often MI_04 without service) also pin
  "Integra" texts and a Start without a driver: update them with the new rule, or pass the count another way.

## Checks

Would have caught this before release (for the project's checks list): a table test over recorded PnP layouts from the
field logs, one row per (bus name, layout, driver) seen on real devices, incl. `Goggles3-*` and `e3t-*` with the same
layout, asserting what goes on USB per row (nothing / 00/ff only / handshake). The 1.7.0 rule "layout says Integra"
was only tested with the Integra's e3t; the same layout under the Goggles 3 never appeared in a test. Plus a live
check G-e3t: Goggles 3 switched on by charging, cable in, run the console once.

## Cost notes
- Stage 1: most turns went to finding how html/JS fill a template (no helper for placeholders in static screens); an agent-map note on that would save ~4 turns.
- Stage 2: one failed i18n test needed scripts/sync_shell_i18n.py (inline table); say so in the stage plan to save a turn.
- Review fixes: the neg_control against an old ref is trivial for a new test file; use --ref HEAD with the changed source files.
- Review-2 fixes: one wrong slice (my script cut past not_goggles3_text); anchor on the next def, not a later one.
- Review-3 fixes: most turns went to the reach_service_mode signature: an always-passed kwarg broke 53 tests in 15 files with old fakes; grep 'reach_service_mode.*lambda' in tests before threading a new argument saves a full run.
- e3t Goggles 3: most turns went to reading the decision path across 5 files and a 3.5-minute run that found the window tests fake only `list_goggles` (real-bus guard); an agent-map line "GUI tests fake winpnp.list_goggles only: a new winpnp call in gui/home needs fixture updates" and splitting console and window into two stages would save ~8 turns.
- Review e3t fixes: cheap because the window patch and the locale script were kept in the scratchpad; most turns went to the reviewer's test pinning one handshake (it decided refuse-with-own-text over the silent wait) and the system python failing sync_shell_i18n.py (needs venv313; say so in the stage plan).
- Review e3t round 2: most time went to one 4.5-minute run of 111 test files (a broad grep incl. i18n/list_goggles); a lane-listed "files that grep the e3t names" set would cut it to the ~60 that matter.
- Review e3t: most turns went to tracing Goggles.open -> detect -> _classify -> reach_service_mode across 3 files; an agent-map line "what goes on USB per verdict (asked / handed / zv902)" with file:line would save ~3 turns.
