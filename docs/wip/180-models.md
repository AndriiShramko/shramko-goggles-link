# Lane 180-models: model and firmware only from the goggles, honest analog status per model (T17-7, 17.12)

Analog lead's verdict (17.12, report n3-g2): analog on the N3 exists only on firmware 01.00.0900; Goggles 2 has another
radio, research only; Integra nothing. Branch `wip/180-models` from `76b8cf4` (train-180). Nothing pushed, no goggles.

## How the model is read now (before and after)

- Before: `orchestrator/device_profiles.py` `_name_code()` took a model code from the USB name ("integra", "n3",
  "goggles3", "goggles2"); the analog panel's `gui/analog.py` `usb_facts()` showed the row `other_goggles` with that
  model for a single device named so (model by USB name). The Goggles 3 gate itself was already a read:
  `identity()` getprop `ro.product.device` == `e3t_zv902` before the firmware read, and item 6's identity answer
  (`_default_ask_model`, DUML 00/ff) for an `e3t-<serial>` device.
- After: `gui/analog.py` `model_of(device, code)` maps only what the goggles answered (getprop `ro.product.device`, or
  the identity answer's code) to g3 / n3 / g2 / integra / unknown; `firmware_in()` takes the DJI firmware number from
  the getprop list (the rule of `deploy_goggles3.firmware_of` and `n3_report.j_firmware`); `model_status()` gives
  n3_fw / n3 / g2 / integra / None. A USB name never gives a model: `usb_facts()` returns `model_unread`.
  Unknown or empty answer = not a Goggles 3 (rows `adb_other` / `not_read`, nothing offered).

## Plan and status

- [x] 1. `gui/analog.py`: `model_of`, `firmware_in`, `model_status`, `read_other_model` (one more read-only `getprop`
      list after the G3 gate refused a known other model), `_other_row`; `usb_facts` -> `model_unread`;
      `check()` on `model_unread` in ADB mode = `_read_model_only()` (getprop only: no reach, no USB packet, no CLI);
      the read is tied to the USB device key (`usb_key`).
- [x] 2. Panel (`gui/ui/shell.html` `anaRowText`): `other_goggles` with `status` -> `analog.row.model_<status>`
      ({fw}, {need}); row `model_unread`; only Ask for analog on N3 / Goggles 2 / Integra, never Keep, Try, Update,
      Remove. Goggles 3 rows unchanged (Keep first).
- [x] 3. Channel (`gui/analog_channel.py`): `model_is_goggles3()` skips a firmware or version entry whose `model` is
      not Goggles 3 before any other check (never offered, never an error); unknown sections and fields ignored;
      `other_models(doc)` = the one place where the non-G3 section will be read (format from the analog lead by
      19.12), returns {} now.
- [x] 4. Texts: 6 keys `analog.row.model_*` in all 14 languages, right after `analog.row.other_dji`; inline English
      synced (`py -3.13 scripts/sync_shell_i18n.py`: needs Python 3.13, 3.11 fails on `read_text(newline=)`).
- [x] Tests: `tests/test_gui_180_models.py`; three old tests updated to the new rule (`test_analog_read.py`
      USB-name rows and the unknown device of `test_wrong_model_no_package_calls`, `test_analog_e3t_172.py` getprop
      e3t_zv901 -> Integra status).
- [x] NEG on 76b8cf4 (gui/analog.py, analog_channel.py, shell.html, 14 i18n files): NEG OK, 23 failed / 3 passed
      on the old code (`U:/Temp/goggles-video/180/models/neg.log`).
- [x] Affected tests: `tests/test_analog*.py`, `test_gui_i18n.py`, `test_gui_ui_rules.py`, `test_i18n_all_keys.py`,
      `test_gui_contract.py`, `test_gui_180_models.py`: 729 passed, 4 skipped, exit 0 (`tests.log`).
- [x] Gates `--only G1,G2,G5,G6,LINKS`: 5 run, 0 failed, exit 0 (`gates.log`); G3, G4, G7, G8 left to the lead.
- [x] Snapshots, headless Edge 1100x760 (`GGL_180_MODELS_SHOTS=<folder> pytest tests/test_gui_180_models.py -k
      screenshots`): `U:/Temp/goggles-video/180/models/analog-panel-{n3_0900,n3_other,goggles2,integra,model_unread}-1100x760.png`.
- [x] Lead 17.12, common path: a Goggles 3 plugged in normally (stock, name Goggles3-<serial>) goes the Goggles 3 path
      unchanged: row `goggles3` with Check (never `model_unread`), service mode, getprop gate, then 01.00.1600 = Keep
      first (Install primary, Try second), 01.00.1400 = Try; Edge shows the cards in that order. The USB name only
      lets it into that path; the model is still decided by getprop. No code change: the test
      `test_a_goggles3_plugged_in_normally_goes_the_goggles3_path_as_before` passes on the 76b8cf4 code too
      (neg_control "NEG BAD" = same behaviour, `same-as-76b8cf4.log`); new module 28 passed, 1 skipped; gates 5 run,
      0 failed, exit 0 (`gates2.log`).
- [x] Review 39 F2 (lead 17.12), commit edd2d3c4: `validate()` reads every version entry, any `model`, first
      (`_raw_versions`): the PERMANENT_SIGNERS rule (`_claims_permanent`) and the withdrawals (`_withdrawn_sha`,
      new channel key `withdrawn`) come before the model filter; the sticky set (`_accept`) and `ChannelView.withdrawn`
      take them; `installed_withdrawn` also answers when the firmware is listed only under an unread `model`. Entries
      of another or unread model are still never offered or installed. Panel unchanged: such a firmware still gets
      `fw_unknown` (with Remove) before `installed_withdrawn` in `_choose_row`.
- [x] Review 39 F3: `test_install_on_the_ready_row_only_with_a_keep_card` (`gui/analog.py` ready row).
- [x] Tests (`tests/test_gui_180_models.py`, 4 new, 27 cases). NEG, logs in `U:/Temp/goggles-video/180/models/f23/`:
      withdrawal vs b3ce7045 NEG OK 6 failed; signer-before-filter vs b3ce7045 NEG OK 12 failed; never offered vs
      76b8cf4 (before the filter; on b3ce7045 it passes, behaviour kept) NEG OK 7 failed; F3 vs a mutant commit
      b0bceff7 (`acts = ['install'] + ['start'] + held`, on no branch) NEG OK 1 failed. Analog tests
      (`test_analog*.py`, `test_gui*analog*.py`, `test_gui_180_models.py`): 649 passed, 4 skipped, exit 0; gates
      `--only G1,G2,G5,G6,LINKS`: 5 run, 0 failed, exit 0.
- Not done: Mac app (`mac-app/`, Swift; it does not use `gui/analog.py`) has no analog panel change here. Which
  property carries the N3 firmware number is not verified live (same rule as `deploy_goggles3.firmware_of`). A
  stock N3 / Goggles 2 (no adb) shows `model_unread`: nothing is sent to it to learn the model. If the analog lead's
  new section comes with a higher `contract` number, 1.8.0 shows "update the program" (`contract_newer`).

## Live check (no N3 / Goggles 2 here)

An N3 on 01.00.0900 in ADB mode and one on another firmware, a Goggles 2 (stock and rooted with adb): open the
analog panel, press Check, the row says the model and the read firmware, no Keep/Try, and `adb` saw only `getprop`.

## Cost notes
- 17.12 lane 180-models: most turns went to finding where the model is decided (USB name in `device_profiles._name_code`,
  `gui/analog.py` `usb_facts` / `identity` / `_reach_chosen` / `_choose_row`, the JS row text in `shell.html`
  `anaRowText`); an agent-map line "model of non-G3 goggles: gui/analog.py model_of + usb_facts + _choose_row;
  row texts shell.html anaRowText" would have saved about five turns. Running the gates in the background while
  NEG swapped files made a second gates run necessary: run them after NEG, not beside it.
- 17.12 F2/F3: about 15 turns; most went to reading the channel's validate / view / accept and the ready row to plan
  the order. A NEG for "remove the condition" needs a mutant ref: one command builds it with `git commit-tree` (temp
  index), a `--mutate` option in neg_control.py would make that one flag.
