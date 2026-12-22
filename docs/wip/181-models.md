# Lane 181-models: Analog FPV on DJI Goggles N3 and DJI Goggles 2 from the channel's `models` (1.8.1, 18.12)

Andrii 18.12: "N3 и Google 2 должны быть в нашей программе, в нашем аналоге тоже. И уже выпущены должны быть".
Branch `wip/181-models` from `origin/train-181` (95cbdc73), on top of 1.8.0's `wip/180-models` (95e8ba2e). No goggles,
no adb was run. The analog repo had no `release/v0.6.0` and no c69489b (`git branch -a`, `git log --all` on 18.12):
the fixtures follow the analog lead's description (top-level `models`, `product`, `needs`, `firmwares[].versions[]`
with the Goggles 3 fields, `modes`, `status: experimental`, `tested_live`, `writes`).

## Decisions this lane follows
- Brief 18.12 rules: (1) model only by `getprop ro.build.product` in a shell; (2) top-level `firmwares` = Goggles 3
  only; (3) `models[product]` present: offer, absent: the 1.8.0 row; (4) no shell: say what is needed, send nothing.
- Analog lead 18.12 09:35 (Andrii: "Сначала надо делать с записью на очки"): N3 / Goggles 2 get the SAME panel as
  Goggles 3, Keep first, Try second, Remove / On / Off when installed, driven by the entry's `modes`.
- Lead decision 18.12: Keep writes ONLY the paths of that product's `writes` in the signed record, through the Goggles
  3 machinery; `/vendor/...` allowed when listed; `/system`, `/dev/block`, bootloader, radio never (the record is set
  aside for that model, Goggles 3 untouched); no `writes` = no Keep (review 39 H1, lead 18.12: and no Try: not runnable at all). Facts of
  N3 / Goggles 2 keyed by product + bus name.

## What changed (file:line on head)
- `gui/analog_channel.py`
  - :325 `MODEL_STATUSES`, `MODEL_NEEDS`, `MODEL_MAIN_STATUSES`, `MODEL_WRITES_ROOTS` (/vendor, /data).
  - :342 `_never_written`; :348 `_model_version` (G3 version rules + `experimental`, `tested_live`, writes from the
    version else the model, a never-written path refuses the record); :365 `_model_entry`; :389 `other_models`
    (an entry that fails, a product twice or e3t_zv902 is set aside, never a ChannelError).
  - :406 (superseded by review 39, see below) `model_write_allowed` / `model_writes_ok` (G3 allowlist, or inside /vendor/... or /data/..., never a
    never-written path, never Goggles Link's own /data/local/tmp files).
  - :444 `validate`: the signer rule and withdrawals also read the `models` versions (F2); :462 rule 2, a top-level
    firmware whose `device` is not e3t_zv902 is skipped; result has `models`.
  - :624 `ChannelView.model_listed` / `model_info`; :633 `_fw` (top level for G3, `models` for other products);
    :654 `_offer` for model versions (writes by the model rule, review 39: no writes = not runnable), :670 Keep key = G3's
    PERMANENT_KEYS or a model version with listed writes; :686 `for_goggles` main = recommended or experimental for
    models, `g['model']` = name and needs. `known_firmware_names` and `installed_withdrawn` go through the same split.
- `gui/analog.py`
  - :110 `model_key(product, bus_name)` (sha256, never a G3 key); :127 `keep_gate(..., key=None)`.
  - :435 `usb_facts` model_unread carries the bus name; :525 `identity_model` (getprop ro.build.product,
    the model of ro.product.device, incremental); :584 `read_other_model` reads ro.build.product and the incremental.
  - :747 `_choose_row`: a read of a listed model goes on through the Goggles 3 rows; :755 row `model_no_shell` (no
    actions); :818 no Update on N3 / Goggles 2 (its power-cycle wait is Goggles 3's).
  - :1313 `_read_model_only`: listed product = `_read_tail` (:1376, the G3 read after identity: channel card, the
    package's read-only `status`) under `model_key`; :1338 `_key()`, :1348 `_on_usb()` replace `bus_key(self._bus)`
    where facts are keyed (check D15, `_look_usb`, `retry_restore`, `_spawn_checked`, `held`); for a Goggles 3 they
    return exactly `bus_key(self._bus)` / the old condition.
  - :1202 `_adb_devices` (the runner's device check) also accepts the pinned listed model, re-read by getprop.
  - :1698 `_spawn_checked` re-reads by `identity_model` for a model read; :1750 / :2076 an install on N3 / Goggles 2
    ends without `usb-off` (v0.6.0 verbs have none); `_act` shows install as 1 step there.
- `gui/ui/shell.html`: :440 `ana-model-note`, :955 `anaNeed`, :987 `model_no_shell` text, :1049 the note line
  ("Experimental on {model}: not checked live by us on this model. Owners of these goggles test it." + needs line)
  above the Goggles 3 cards of a listed model. Inline English synced (`py -3.13 scripts/sync_shell_i18n.py`).
- `gui/ui/i18n/*.json` (14): `analog.row.model_no_shell`, `analog.model_note`, `analog.needs.root_adb`,
  `analog.needs.root_adb_openg2`, after `analog.row.model_unread`.
- `tests/test_gui_181_models.py` (35 tests); `tests/test_gui_180_models.py`: the two getprop-list assertions now
  include the added `getprop ro.build.product` and `getprop ro.build.version.incremental` reads (rule 1).

### Gaps closed after `cce3493a` (lead 18.12: PC screen gate, Update per model)
- Gap 1, PC screen start check. No record and no v0.6.0 verb pauses a kept Analog FPV on N3 / Goggles 2 for one
  power-on (`boot-off`/`boot-on` change the next boot, `end` ends a Try), so the honest answer is the refusal branch:
  - `gui/analog.py:58` `MODEL_PRODUCTS`; :147 `keep_gate` returns `'keep_model'` when the bus name has no Goggles 3
    key and a Keep fact is `model_key(product, bus)` of N3 / Goggles 2 / Integra. A yes to P1 (window) and
    `--cli --pause-analog` (console) do not pass it. 1.8.0 code read such a bus as "unknown goggles": `'keep'`, and a
    pause yes passed it, so the PC screen started over a running analog.
  - `gui/stream.py:82` `ANALOG_KEEP_MODEL_TEXT` (window, `py.stream.analog_keep_model`, 14 languages) and
    `shramko_goggles_link.py:3055` (console): "cannot pause it on this model yet, so the PC screen did not start;
    remove Analog FPV in the panel first; you can Keep it again later".
  - `shramko_goggles_link.py:1641` the Goggles 2 bridge path (it runs before `start_gate`) refuses a `keep_model`
    fact of its PnP bus name before any packet.
  - "Kept from another PC": `gui/analog.py:549` `model_kept_on(shell)` reads `getprop ro.build.product` and one
    `ls -d` of the record's `writes` paths for that product (read-only); `shramko_goggles_link.py:3666`
    `n3_analog_kept`, called at :3701 in `n3_video` before the bridge is pushed: found paths stop the N3 PC screen.
    Goggles 2 from another PC: not done (its bridge path has no shell by design; see Not verified).
  - Goggles 3: its bus names always have a key, so the new branch never runs for them; the tinkerglass handover in
    `orchestrator/tg_coexist.py` is untouched.
- Gap 2, Update per model: `gui/analog_channel.py:330` `MODEL_UPDATE_NEEDS = ('root-adb-openg2',)`: the Goggles 2's
  root ADB lives on the goggles, so after a power cycle the same device comes back with a shell; the N3's root ADB is
  opened by Goggles Link's N3 step for one power-on, so its restart cannot be followed safely.
  - `gui/analog.py:1368` the model info carries `update`; :852 a model without it gets `installed_newer_model`
    (Remove / On-Off, no Update; text "Remove, then Keep again", 14 languages); :1677 `update()` refuses it.
  - :2190 `_back_on_usb`: a model is back when the USB list shows the same device (USB key of the read) in ADB mode;
    :2173 then `_key()` (product by getprop + bus name) must equal the read's key, no service mode for a model, and
    `_spawn_checked` re-reads the product by `identity_model` before `status` and `install`. Goggles 3 keeps
    `usb == 'goggles3'` and `bus_key(self._bus)` (`_key()` returns exactly that for it).
- Tests: 10 new in `tests/test_gui_181_models.py` (45 total). `as_installed()` maps the fake package store's fixed
  sha256 to the installed version's zip (the real store records the offer's zip); without it every model install
  read as "newer available", which the old hidden Update masked.

## Goggles 3 unchanged (diff review)
Every G3 branch takes the old value: `_key()` = `bus_key(self._bus)` when the USB is not model_unread; `_on_usb(r)` =
`usb == 'goggles3' and bus_key == r.bus_key` for G3; `for_goggles('e3t_zv902', ...)` reads the same top-level entry
with main = recommended; `keep_key` = `key in PERMANENT_KEYS` (no `for_model`); `_run_model` False; `_pin_model` None.
Only G3-visible difference: a channel whose `models` holds a non-withdrawn `permanent` version is accepted only under
the main PC key (the F2 signer rule, now covering `models`). Test proof below (G3 tests green, outputs unchanged).

## Proof (logs in `U:/Temp/goggles-video/181/models/`)
- NEG vs origin/train-181 (gui/analog.py, analog_channel.py, shell.html, 14 i18n): `neg.log` NEG OK, 36 failed /
  54 passed (181 + 180 files); `neg2.log` the 31 new-behaviour tests: NEG OK, 31 failed. The 4 tests
  `*keeps_the_180_row` pin unchanged 1.8.0 behaviour and pass on both (4 passed on head).
- Affected tests (`test_analog*.py`, `test_gui*analog*.py`, `test_gui_180_models.py`, `test_gui_181_models.py`,
  `test_gui_i18n.py`, `test_i18n_all_keys.py`, `test_gui_contract.py`, `test_gui_ui_rules.py`, `-x`): 801 passed,
  4 skipped, exit 0 (`tests.log`). The N3 needs text carries the firmware as `{need}` (the panel's banned-words test
  forbids firmware numbers in analog texts).
- Gates `--only G1,G2,G5,G6,LINKS --base origin/train-181`: 5 run, 0 failed, exit 0 (`gates.log`).
- Gaps (after `cce3493a`): `neg3.log` NEG vs `cce3493a` (gui/analog.py, analog_channel.py, stream.py,
  shramko_goggles_link.py, shell.html, 14 i18n), the 10 new tests: NEG OK, 10 failed.
- On `59252980`: affected tests (the set above plus `test_console_pause_gate_172b.py`, `test_assistant_adversary.py`,
  `test_bridge_goggles2.py`, `test_n3_adb.py`, `test_tg_adversary_intake.py`, `test_gui_stream*.py`): 906 passed,
  8 skipped, exit 0 (`tests2.log`). Gates `--only G1,G2,G5,G6,LINKS --base origin/train-181`: 5 run, 0 failed
  (`gates2.log`).

## Adversary verdict FIX on `cce3493a` (review 39): done in `5e571b9f` (18.12)
Proofs: vault `01 - Projects/Shramko Goggles Link/lead-reports/review-39/adversary-181-models.md`. Tests in
`tests/test_gui_181_models.py` (section "review 39"); file:line on `5e571b9f`.
- [x] 1 HIGH (H1): `gui/analog_channel.py:683` `_offer`: a model version whose `writes` fail `model_writes_ok` (empty
  included) is not runnable (no Keep, no Try); `gui/analog.py` `_choose_row` row `model_no_analog` (no actions; text
  "There is no Analog FPV for this goggles model yet", 14 languages, inline English synced). `gui/analog.py:2343`
  `_model_run`: every run on N3 / Goggles 2 (the read's status, the press's status, the verb, the Stop's `end` by the
  session params) gets `model` and the validated writes, never None; `gui/analog_runner.py:373` `judge(model=...)`:
  on a model `writes=None` becomes `[]`, the check always runs. Goggles 3 runs pass no `model` and keep `None`
  (unchanged by the brief: G3 behaviour must not change). Tests `test_h1_a_model_version_without_writes_is_not_runnable_and_the_panel_says_no_analog_yet`,
  `test_h1_the_write_check_of_a_model_run_always_runs_and_none_never_skips_it`.
- [x] 2 (M1): `other_models` counts the raw `product` of every entry (strip, lower) before checking; a product named
  twice goes whole, also when one copy fails. `test_m1_a_product_listed_twice_is_set_aside_also_when_one_copy_fails`
  (bad first, good first, upper-case copy).
- [x] 3 (M2): `gui/analog_channel.py:330-352` built like the G3 allowlist: `MODEL_WRITES_DENIED_DIRS`
  (/system, /dev/block, /vendor/firmware, /vendor/etc/init, /data/adb, /data/local/tmp), `MODEL_WRITES_DENIED_WORDS`
  (+ modem), `_MODEL_DENIED_MODULES` (/vendor/lib*, /vendor/lib*/modules), outside /vendor/... and /data/..., a folder
  holding a denied one, '.', '..', '//': `_never_written`, which sets the model aside and wins over any record.
  Allowed: `MODEL_WRITES_ALLOWED_DIRS` (/vendor/tinkerglass, /vendor/shramko-analog, /data/tinkerglass,
  /data/shramko-analog) or an exact file of `MODEL_BOOT_HOOK_FILES[product]` (empty for N3 and Goggles 2).
  `model_write_allowed(path, product)`, `model_writes_ok(writes, product)`; `model_kept_on` passes the product.
  Tests `test_m2_the_deny_list_wins_over_any_record_and_sets_the_model_aside` (21 paths, version and model level),
  `test_m2_a_model_writes_only_under_its_project_folders` (13), `test_m2_the_boot_hook_table_is_empty_for_n3_and_goggles2_and_takes_exact_files_only`.
- [x] 4 (M3): `wrote_as_declared(writes, wrote, allowed=write_allowed)`; a model run's `judge` passes
  `model_write_allowed(p, product)`. `test_m3_the_post_run_check_of_a_model_uses_its_own_rule_not_the_goggles3_allowlist`
  (a Keep writing /vendor/shramko-analog/n3_analog ends `installed`).
- [x] 5 (M4): `gui/analog.py:113` `_MODEL_BUS_UNIT` (`<name>-<SN>`, 6-64 letters and digits, one digit at least);
  `model_key` = sha256(product | unit serial), else None, so the guard at `_spawn_checked` refuses Try and Keep
  (`changed`); `keep_gate`'s `keep_model` branch follows by itself (None is in no fact list).
  `test_m4_a_bus_name_without_a_unit_serial_is_the_unknown_key_and_try_and_keep_are_refused`.
- [x] 6: `update()` on N3 / Goggles 2 is refused in `_act` (`not_startable` when the model has no `update`), not
  only hidden (gap 2; `test_n3_update_stays_hidden_and_says_remove_then_keep`).
- [x] 7 (L2): `test_l2_a_press_is_refused_when_another_unit_of_the_same_model_sits_on_the_same_port` (`_on_usb` key
  compare) and `test_l2_the_runners_device_check_reads_the_product_again_before_each_run` (`_adb_devices` re-read of
  ro.build.product). Mutation run (`mut-l2.log`): each check broken, its test fails (1 failed each), file restored.
- [x] 8 (L3): `for_goggles` `g['model']['tested_live']` = the main version's; `_read_tail` copies it into the read;
  shell.html `ana-model-note` drops `analog.model_note` when `tested_live` is true (needs line stays). No new text.
  `test_l3_the_not_checked_live_note_follows_tested_live` (False, True).
- 181 tests changed to the new rule: a version without writes no longer Tries; `/vendor/bin/n3_analog` is not a
  project folder (now `/vendor/shramko-analog/`); `/etc/analog` and `/data/local/tmp/...` moved to the deny test.
- Proof on `5e571b9f` (logs in `U:/Temp/goggles-video/181/models/`): `neg4.log` neg_control `--ref 627d7bbc`
  (analog.py, analog_channel.py, analog_runner.py, shell.html, 14 i18n), the review 39 tests without L2: NEG OK,
  45 failed / 45 selected. `tests3.log`: the 41 affected files (set of `tests2.log`): 953 passed, 8 skipped, exit 0;
  no Goggles 3 test file changed. `gates3.log`: `--only G1,G2,G5,G6,LINKS --base origin/train-181`: 5 run, 0 failed.

## Not verified live
- Review 39: the real N3 / Goggles 2 Windows bus names. `model_key` assumes `<name>-<unit serial>` (6-64
  letters and digits, one digit at least); a real name without that form gives the unknown key, so Try and Keep are
  refused there (safe side) until the form is known. The folder names in `MODEL_WRITES_ALLOWED_DIRS`
  (`/vendor/shramko-analog`, `/data/shramko-analog`, `/vendor/tinkerglass`, `/data/tinkerglass`) are this lane's
  choice: a serial 6 record writing elsewhere is not runnable until a Goggles Link release adds its folder or a
  boot-hook file after the goggles-safety review. Whether `/vendor` on these goggles links into `/system`: not known.
- N3 (root ADB on 01.00.0900) and Goggles 2 (OpenG2 root ADB): no goggles here (in use by another job), no adb run.
- The v0.6.0 package itself (dispatcher by ro.build.product, its `status` fields on N3 / Goggles 2): not on the analog
  origin on 18.12; tests use the fake CLI. The real signed serial 6 record (its `writes`) comes later.
- Whether an N3 in its adb composition and a rooted Goggles 2 get a Windows bus name that `usb_facts` turns into
  `model_unread` (the 1.8.0 classification) is not verified live.
- Not done here: the Mac app (`mac-app/`, Swift). Goggles 2 "kept from another PC": the bridge path sends only
  heartbeat, identity, simulator mode and video and has no shell, so it cannot read the goggles' files; only this
  PC's Keep fact stops it. Update on N3 stays hidden (Remove, then Keep) by design of gap 2.
- Not verified live: that a Goggles 2 with OpenG2 root ADB keeps the same Windows instance id (USB key) and comes back
  in ADB mode after a power cycle (the Update wait needs both; otherwise it times out and leaves the goggles as
  `remove` left them). The window's bridge start passing `--goggles` with the Goggles 2 bus name (without it the gate
  falls back to the 1.8.0 "unknown goggles" refusal).

## Cost notes
- 18.12 review 39 fixes: ~30 turns. Most went to finding where runs start (three `runner.start` callers, the Stop's
  `end` reusing session params) and the fake CLI's `script`/`final` shape for a reported `wrote`. Cheaper: an
  agent-map line "analog runs: `_read_tail` status, `_spawn_checked` status + verb, runner `end` from `_session`;
  fake final: `FakePopen.script[verb] = {'final': tr.final(...)}`".
- 18.12 gaps part: ~45 turns. Most went to mapping where the PC screen gate is asked (window, console `start_gate`,
  the bridge and N3 paths run before it) and to a fake package store that records one fixed sha256 (every model
  install read as "newer"). Cheaper: an agent-map line listing every PC screen entry and whether it passes
  `start_gate`; a fixture note on `FakePackages.mark_installed`. Stopped before the adversary fixes (turn budget).
- 18.12 lane 181-models: most turns went to reading the G3 machinery (`_spawn_checked`, `_finished`, facts keyed by
  `bus_key`) to build a parallel Try path, then the correction (Keep on N3/G2) made the parallel path the wrong shape.
  Cheaper: settle "Try-only or full G3 panel" with the analog lead before the lane starts; an agent-map line "analog
  verbs flow: gui/analog.py _act -> _spawn_checked -> runner; facts by bus_key; rows _choose_row" saves ~4 turns.
- Second part: the runner's own device check (`_adb_devices`, set as `runner.adb_devices`) refused the model's status
  with `no_device` and cost two debug turns; a docstring pointer from `_read_tail` to `_adb_devices` would have shown
  it. neg_control prints only the tail of the run: use `-k` to split new-behaviour and kept-behaviour tests.
