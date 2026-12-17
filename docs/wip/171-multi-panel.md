# Lane 171-multi-panel (GAP 1: the Analog FPV panel acts on one chosen Goggles 3)

Base: train-171 b4197d3. Brief: U:/Temp/goggles-video/g8-171/multi/lane-171-multi-common.md.

## Status

- [x] Panel choice (9e929b3 + the commit that ticks this): `gui/analog.py` `usb_census` (`g3`, `adb` per device),
  `usb_facts(census, chosen)`, `pinned()`, `one_adb()`/`identity()` (exactly one adb device with a usable serial,
  pinned by `-t`), `AnalogApi._choose`, `_reach_chosen`, `_adb_devices` (the runner's gate before every CLI run),
  `_spawn_checked` (USB list first, then adb), A2 rows `chosen_not_g3`, `chosen_gone`, `adb_other`, `no_goggles3`;
  snapshot `goggles`; page passes `api.goggles.devices().selected` to `open`/`check`, shows `analog.target`; i18n
  (en, inline English, 13 languages; `analog.row.two` and `analog.code.usb` re-translated to the new meaning).
  Tests: `tests/test_analog_multi_goggles.py` 18 (NEG OK: 18 failed on b4197d3 with gui/analog.py and shell.html
  swapped back); A2 fixture + 4 rows (DOM test in headless Edge 37 cases); old-behaviour assertions updated in
  test_analog_read (G3+Integra no longer 'two', wrong model row), test_analog_release (odd serial via devices()),
  test_gui_u166_analog and test_gui_168_building (open gets the choice, null). Touched suites: 471 passed
  (test_analog_*, u166, i18n, contract, adversary) + 95 (i18n_all_keys, stream_gate_order, 168, 169, mac contract,
  ui_rules); ruff clean.
- [x] Report `U:/Temp/goggles-video/g8-171/multi/171-multi-panel-report.md`.
- [x] ADV-1 (adversary review 14.12, check file U:/Temp/goggles-video/g8-171/multi/171-multi-panel-check.md; fix
  round, the commit that ticks this): `_await_power_cycle` (Update step 2) now requires `bus_key(self._bus)` not None
  and == the read's `bus_key` BEFORE `_reach_chosen`, else `_Refused('changed')` with the read dropped: other goggles
  on USB after the power cycle get no service-mode switch. `tests/test_171_multi_panel_adv.py` 2 passed; NEG with
  gui/analog.py of 96e4677: 2 failed, NEG OK. Minors done: `_choose` clears `_pin` with the read; Try-and-Stop test
  now presses Stop (end + status on serial/transport 7, `restored`); the Stop-after-leaving test requires
  `not_restored`. adv + multi_goggles + wiring + read: 121 passed; ruff clean. NEG on b4197d3 (gui/analog.py,
  shell.html; multi_goggles + adv): 20 failed, NEG OK.
- [ ] Minors left (not trivial, safe): a `not_read:adb_other` refusal from `_spawn_checked` shows the generic code
  text (page `anaCodeText` could map it to `analog.row.adb_other`; needs the headless-Edge harness to show the status
  line to prove it); the chosen `e3t-<SN>` that is really the Goggles 3 in charger boot reads "is not a DJI Goggles 3"
  (wording; a new key in 14 languages); a DJI RC / drone with only MI_00..02 gives a false `adb_other` (safe refusal,
  `winpnp.mode` heuristic, lane 171-multi-bridge).

Not verified: no live run (lane rule; the lead's G8): the real `deploy_goggles3.Adb.devices()` rows and
`reach_service_mode` under the pin on the Goggles 3 + Integra bench; the window with a real Goggles-screen choice.

## How the panel's actions reach USB and adb (found 14.12)

- Open, Check: `open(goggles)` / `check(goggles)` -> `_look_usb` (PnP list only). Check -> `_read_goggles`:
  `_reach_chosen` (adb server list; then `shramko_goggles_link.reach_service_mode` with SHRAMKO_GOGGLES pinned to the
  chosen bus name) or the guard path (no reach) -> `identity` -> `runner.start('status')`.
- Try, Install (Keep), Remove, Update, boot, usb-off, clean up, retry restore: `_act` -> `_spawn_checked` (USB list,
  bus key, `identity`, `status`, verb) and `_follow` / `_await_power_cycle` (Install's usb-off, Update's step 2).
- Stop: `runner.request_stop()` -> the Try's `end` (and its status) through `Runner._execute`.
- Every CLI run (`Runner._execute`) asks `adb_devices` = `AnalogApi._adb_devices` first: all checks again, else
  refused `no_device`, nothing started. The CLI gets `--adb --expect-device <serial> --no-service-mode`; with exactly
  one adb device its `-s <serial>` reaches only that one.

## Requests (files this lane does not own)

1. `gui/jsapi.py` `AnalogApi.open`/`check` and `tests/test_gui_contract.py` PLANNED: the page methods now take
   `goggles=None` (`gui/analog.py AnalogPage`); the contract still reads `(self)` (calls without it still work).
2. `shramko_goggles_link.py` (lane 171-multi-bridge), CLI analog paths that still count or ask every device:
   - `reach_service_mode` -> `Adb.find_goggles` (`orchestrator/deploy_goggles3.py` 287-313) asks
     `getprop ro.product.device` of EVERY adb device in state `device`, also one that is not the chosen goggles; the
     panel now refuses before the reach when adb lists more than one device or one while the chosen goggles are in
     stock mode, but the console/PC screen path still asks them all.
   - Without `--goggles`, `reach_service_mode` -> `winpnp.list_goggles()` -> `pick_device()` takes the only zv902,
     else an unknown device (identity request 00/ff), else another model: while the Goggles 3 is off the bus during
     its mode switch it can pick the Integra. The panel pins the name; the console does not.
   - `analog_gate(bus)` (line ~2181) keys the PC screen gate by `--goggles` only; without it the key is unknown and
     every stored analog fact of every goggles blocks, also when exactly one Goggles 3 is on USB.
   - `_stop_bundled_adb` / `kill-server` restarts adb for every device (skipped while an analog run lives).

## Cost notes

- 14.12 worker: most turns went to finding how the selection could reach the panel without the files of other lanes
  (host.py, goggles.py, jsapi.py) and to old-behaviour asserts in four other test files found one suite at a time;
  cheaper: an agent-map line for the analog panel (entry points, its tests, the page's `analogCalls` checks) and
  running every test file that greps `analog` once at the start.
- 14.12 fix round: most turns went to finding how a refusal code becomes the status line (page `anaCodeText`,
  not in analog.py) to judge the `not_read:adb_other` minor; cheaper: the check file naming the render function and
  whether a DOM test covers the status line.
- 14.12 adversary: most turns went to tracing which reach/adb call sites compare the bus key (check, Update wait,
  spawn, runner gate); cheaper: one table in this file "call site -> USB check -> key check -> adb/DUML" kept by the lane.
