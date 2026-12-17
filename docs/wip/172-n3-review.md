# SHIP

Independent review of branch `wip/172-n3-window` (4 commits on top of `origin/main` `e406418`),
diff against merge-base. Reviewer ran targeted pytest and ruff, verified the neg control on a clean
`origin/main` worktree, and read every touched file plus the reused launcher/device paths. Nothing was
run against goggles or the exe (a live G8 holds the lock). No N3 on this PC, so no live verification —
same limitation the builder states.

The change answers Andrey 14.12 ("в программе я вижу только Google 3 и Integra… почему нет упоминаний,
что N3 тоже работает?"): Home now shows the N3 as its own truthful state, and the Goggles screen offers
the experimental N3 picture by surfacing the already-merged `--experimental-n3-stream` session behind a
consent gate — no new device command, no new on-goggles hack. The safety-critical guards
(bus-name refuse, consent gate, Stop→restore) are all pre-existing and correctly reused. Findings below
are minor/nits (wording precision, a dead-data docstring claim, pending translations); none block the fix.

---

## (A) Code review

### What was verified green

- **Neg control holds.** Archived `e406418` to a throwaway worktree, copied the new tests in, ran them:
  `test_n3_firmware.py` errors (`ModuleNotFoundError: n3_firmware`); `test_gui_goggles.py` new cases fail
  (`AttributeError: 'GogglesApi' object has no attribute 'n3_stream'`, and `'n3_stream' not in
  js.SESSION_KINDS`); the contract/home/markup cases fail too. On the branch: **92 passed** across
  `test_n3_firmware test_gui_goggles test_gui_integra_home test_gui_contract test_gui_i18n`.
  `ruff check` on all touched files: **all checks passed**.
- **Consent gate.** `GogglesApi.n3_stream(risk_ack)` returns `fail('risk_not_accepted')` unless
  `risk_ack is True` (tested for `False` and `None`, with `session.calls == []`). The Goggles-screen
  button is `disabled` until the ack checkbox is ticked **and** the screen is idle
  (`$('gg-n3stream').disabled = !$('gg-n3streamack').checked || !idle`), the box lives in a `data-lock`
  fieldset, and `gui/host.py START_METHODS` registers `goggles.n3_stream` so the POST carries the
  page's one-shot token (replay protection). A path that starts without consent was not found.
- **Home never auto-streams an N3.** `goggles_on_usb()` returns the new `path='n3'` state before the
  generic "ready + Start" fallthrough; `home.html` treats `path==='n3'` as boxed, hides Home's Start,
  and shows only the "Open the Goggles screen" button. (Pre-branch, an N3 fell through to the
  Goggles-3 "ready + Start" 3-tuple — the exact thing Andrey complained about.)
- **Session kind / stop wiring.** `n3_stream` added to `js.SESSION_KINDS`; the Goggles screen's
  `MINE` list includes it; Stop is the normal `clean_stop`, which raises `KeyboardInterrupt` into the
  in-process launcher, so `n3_video`'s `finally` → `n3_restore_stock` runs, and window-close is covered
  by the deadman. No new stop code; the restore is the already-tested path (`test_n3_screen_restore.py`).

### Findings

**A1 (minor) — `n3_firmware.py` is dead data at runtime; its docstring claims otherwise.**
`orchestrator/n3_firmware.py:5-6` says "The window (consent text, the readiness report) and
`docs/n3-firmware.md` read the same map so the program and the page never drift apart." But nothing
imports the module at runtime: `grep -rn n3_firmware --include=*.py` outside tests/docs finds only the
`'n3_firmware'` *string key* for a URL door in `gui/community.py` / `gui/jsapi.py` — not the module.
The consent string's firmware list ("tested on 01.00.0400 and 01.00.0900") in
`gui/ui/i18n/en.json` / `gui/ui/screens/goggles.html` is **hand-duplicated** from
`picture_firmwares()`, and `docs/n3-firmware.md` is a hand-written table; there is no test tying any of
them to the module. So edits to the map will silently drift from what the window and page show. Either
reword the docstring to "the doc mirrors this table" (and drop the "window reads" claim), or add the
sync guard below so the claim becomes true.

**A2 (minor) — "nothing is sent to the goggles" on non-picture firmware is imprecise.**
`gui/ui/i18n/en.json` (`goggles.the_n3_is_not_officially_supported`), `docs/n3-firmware.md`
("Nothing is sent to goggles on these") and `docs/wip/172-n3-tester.md` tell the user that on wall
firmware "nothing is sent to the goggles." The window never gates Start by firmware (it cannot read the
firmware before connecting), so pressing Start on a wall-firmware N3 (e.g. `01.00.1300`) **does**
transmit DUML activation commands — `n3_adb.spawn_shell` writes `N3_STOP_CMD` and `N3_SHELL_CMD` to the
link — before the `d6` wall is hit; what fails is the command channel / composition switch / picture,
and nothing persists. Reword to the outcome ("the picture can't get through; nothing is changed on the
goggles and nothing persists") rather than "nothing is sent." Low practical risk (the packets are the
benign wake/stop DUML commands), but the brief asks the texts be honest.

**A3 (nit) — new i18n keys are English-only.** The 8 new keys live in `en.json` and the `shell.html`
inline English table only; the other 13 language files (`ru/uk/pl/de/…`) lack them, so non-English users
see English for every N3 window string. This is contract-compliant (missing keys fall back to English,
per `gui/i18n/__init__.py` and `test_gui_i18n.py` case (d)) and the window doc notes it — but lane 168's
N3 strings *were* translated into `ru.json` etc., so this lane is less complete than its sibling.

**A4 (nit) — home text uses the word "support".** `gui/home.py N3_HOME_TEXT` / `en.json py.home.n3`:
"N3 support is experimental and community-tested on some firmware." Heavily qualified and honest, but
task A asked for no "supported" phrasing; "The N3 is experimental and community-tested…" avoids the word.

---

## (B) Goggles-safety adversary

Threat model: an N3, a Goggles 3 and an Integra can all sit on the same PC and share one USB VID/PID.
Could the new window path harm the wrong one, send a command to goggles on a wall, leave a black eye, or
write where it must not?

- **Wrong device by id instead of bus name — NOT found.** The N3 is selected by name, not by a shared
  USB id. `device_profiles._name_code()` returns `zv300` only when the USB product/bus name (minus its
  `-serial` suffix) contains `n3`; a Goggles 3 → `zv902`, an Integra → `zv901` (checked before `n3`).
  `n3_adb.refuse_usb()` returns `None` (proceed) only when there is exactly **one** DJI device and its
  code is `zv300`; otherwise it refuses with nothing sent. `dispatch('zv300', …)` is `refused` for the
  receiver and not in `bridge_codes()` = `{zv900, zv901}`, so a G3/Integra can never satisfy the N3 gate
  and is never touched. The Goggles-screen stream box is shown only when `cur.code === 'zv300'`.
- **A command to a firmware on the wall — see A2.** Start is offered on any N3. On a wall firmware the
  activation attempt sends DUML wake commands and then stops (`wait_for_shell` times out, `activate`
  returns 1) with **no composition change and no script push** — fails safe. The only issue is the
  "nothing is sent" wording (A2), not a harmful action.
- **Stop not restoring the DJI screen — NOT found.** GUI Stop → `clean_stop` → `interrupt` (= Ctrl+C)
  into the launcher; `n3_video`'s `finally` runs `n3_restore_stock` (`busybox pkill` WITHOUT `-f`, then
  `start dji_glasses`, then confirm `init.svc.dji_glasses == running`), the deadman repeats it on
  window-close, and the consent text honestly warns a power-cycle may be needed. Reused unchanged and
  already covered by `test_n3_screen_restore.py` / `test_n3_adb.py`.
- **Writes outside /data/local/tmp, or /system / /vendor touched — NOT found.** The pushed scripts
  (`usb_adb.sh`, `stock_usb.sh`, `stop_root.sh`, `stop_revert.sh`) only write under `/data/local/tmp`,
  call `setprop sys.usb.config / service.adb.*`, and `start`/`stop dji_glasses`; `n3_video` pushes the
  bridge to `/data/local/tmp/eyepiece_bridge`. No `/system` or `/vendor` write. Reused unchanged.
- **A path that starts without the consent step — NOT found.** Covered by the consent gate above and by
  `test_n3_stream_needs_the_consent_box_first`.

**B1 (pre-existing, minor — note, no test added).** `shramko_goggles_link.n3_stream_mode` skips
`n3_adb.run` (and therefore the bus-name `refuse_usb` multi-device guard) when
`n3_adb.in_adb_composition()` is already true, going straight to `n3_video`, which pushes the bridge to
whatever the PC's adb server sees rather than re-checking the device by bus name. This is reachable only
if a DJI device is already in an adb composition — a state this program only ever creates for an N3 —
so the practical risk of touching a G3/Integra is negligible. It is 1.6.9 code, unchanged by this
branch (the window merely triggers the same flag), so no failing test is added here (it would fail on
`origin/main` too and is out of scope for this diff). Worth a defense-in-depth bus-name recheck inside
`n3_video` in a later lane.

No real *new* safety defect was found that warrants a failing test: every safety guard the window relies
on already exists and is exercised by the branch's and the repo's existing tests, which I re-ran green.

---

## Suggested guard test for A1 (optional; currently passes — pins the duplication so it can't drift)

```python
# tests/test_n3_firmware_window_sync.py
import json, os, re, sys
from pathlib import Path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'orchestrator'))
import n3_firmware as fw

EN = json.loads((Path(__file__).resolve().parents[1] / 'gui' / 'ui' / 'i18n' / 'en.json').read_text('utf-8'))

def test_consent_names_exactly_the_picture_firmwares():
    consent = EN['goggles.the_n3_is_not_officially_supported']
    named = set(re.findall(r'\d\d\.\d\d\.\d{4}', consent))
    assert named == set(fw.picture_firmwares()), (named, fw.picture_firmwares())
```
