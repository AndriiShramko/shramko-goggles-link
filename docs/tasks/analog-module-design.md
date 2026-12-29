# Analog module in Goggles Link — design of record (#298)

**Status:** design of record for #298, docs-only. The module this design describes is
realized in `main` (the 1.7.1 "spec A0" Analog FPV panel, lane `171-analog`):
`gui/analog.py`, `gui/analog_channel.py`, `gui/analog_runner.py` plus 27
`tests/test_analog_*.py`, all runnable without goggles. This document records the design
point by point against #298's "How we work" step 2. The detailed 1.7.1 train planning
documents are `docs/wip/train-plan/171-analog-panel.md` (the channel, the package, the
runner) and `docs/wip/train-plan/171-analog-coexist.md` (PC screen and analog on one pair
of goggles); the point-by-point mapping of #298 step 2 to the realized module is
`docs/wip/train-plan/298-analog-module.md`.

## 1. The module boundary

The analog function is one module with a small, versioned, program-facing boundary. The
rest of the program reaches analog only through two names:

- `AnalogApi` (the jsapi namespace `analog`) — the panel's Python side: the read path, the
  state machine under one lock, the consent, and the PC-screen gate.
- `pc_screen_gate()` — the gate the PC screen's Start must pass before it may take the
  goggles.

The module is three files in `gui/`: `analog_channel.py` (fetches and verifies the signed
channel, downloads and checks the version zip), `analog_runner.py` (runs one verb of a
checked package at a time, in the program's own hidden `--analog-run` mode), and
`analog.py` (`AnalogApi` + `pc_screen_gate`). The analog package (`analog_cli.py`, protocol
`menu-cli/1`) is never imported — it runs as a child process. #298 asked for "one separate
module folder"; the realized module is three files in `gui/` — see "What #298 still adds"
below.

## 2. The versioned interface

`CONTRACT = 1` (interface_version 1), `PROTOCOL = 'menu-cli/1'`. The runner starts the
program's own executable as `--analog-run <package dir> <verb> <CLI options>`. The verbs are
`status, try, end, install, remove, boot-on, boot-off, usb-off, usb-on`. Every verb is given
`--json`, `--adb <copy of the bundled adb>`, `--out <run folder>`, `--expect-device <serial>`,
`--expect-incremental <build>`, `--label <run id>`, `--no-service-mode`; `--accept-risk` is
passed only when the consent box was ticked, and never for `status`. This is #298's
"start / stop / status / logs" in the package's own vocabulary: `try` / `install` start,
`end` / `remove` / `boot-off` stop and restore, `status` reads, and the run folder's
`run.log` + `summary.txt` are the logs.

## 3. Where the pin lives

#298 pinned the analog release in one small file in this repo (the release version + the
zip's file name + its SHA-256), bumped by one PR per analog release. The realized module
supersedes that static pin with a **signed channel**: `analog-channel.json` + `.sig` on the
`channel` branch of `AndriiShramko/shramko-analog-fpv-link`, fetched from
raw.githubusercontent.com (else jsDelivr), checked Ed25519 over `shramko-analog-channel/1\n`
+ the bytes (trusted keys `mainpc-2026-12`, `laptop-2026-12`), then JSON-typed and
serial-ordered. The version zip's size + SHA-256 is checked before unpack and re-checked
before every run — a mismatch means: **refuse and run nothing**, exactly as #298 required.
A new analog version therefore arrives without a new Goggles Link release; the 1.7.1 spec
states the reason outright — a pin kept here "is the opposite of the goal"
(`171-analog-panel.md`). A version is *startable* only when its `entry.kind` / `protocol` is
python / `menu-cli/1`, its `adb_version` matches the bundled adb, and its `writes` stay
inside the built-in allowlist. The copy built into a release (`gui/analog_channel_builtin.json`
+ `.sig`) shows texts only — it never authorises a download or a run.

## 4. How the app starts and stops the module

Start — the panel's `try` / `install` verb spawns the runner above. Stop — never a kill: the
panel writes `stop.request` into the run folder, the running package polls it and exits by
itself, and `end` starts only after `try` exited. No signal, no timeout that ends a run, no
second process. The write verbs hold `SetThreadExecutionState(ES_CONTINUOUS |
ES_SYSTEM_REQUIRED)` and the window's shutdown block until they end; closing the window
during a `try` sends one Stop and waits.

## 5. How errors and the restore result are shown

A run is *restored* only when exit is 0, the last stdout line is JSON with this
contract/protocol/verb and `ok` true, `state` is in the verb's expected set, "NOT FULLY
RESTORED" appears nowhere, and an immediate `status --json` agrees. Anything else is shown
as "not restored", and a `result.wrote` path outside the entry's `writes` as "not as
declared". The panel shows the run's own code, the CLI's sentence (passed through as text),
and where the goggles are now as the CLI read them back (`state`, `stock_now`,
`needs_power_cycle`, `left`). #298's "if the restore is not confirmed, the app says so and
asks the user to switch the goggles off and on" is the `needs_power_cycle` / power-cycle
fact path.

## 6. What is off by default

Off by default, as #298 requires. Nothing is fetched, checked, started or restored at
program start or in the background. The user sees the risk text and ticks the consent box
before every live start; `--accept-risk` reaches the package only then, and never for
`status`. The panel's `CONSENT_VERBS` are `try`, `install`, `boot-on`, `usb-on`.

## 7. The hard rules (analog SAFETY.md / DISCLAIMER.md)

Enforced by the channel's "Startable" gate and the runner's contract:

- volatile changes only — a power cycle returns the goggles to stock. SAFETY.md: nothing is
  ever written to `/system`, `/vendor`, `/cali` (the radio's calibration), the bootloader,
  the radio's firmware files or one-time programmable memory; firmware images and calibration
  files are only read.
- a version's `writes` must stay inside the built-in allowlist (`/vendor/tinkerglass`,
  `/data/tinkglass`, `/data/local/tmp`, the two named `/cache/upgrade_test` files); widening
  the allowlist is a Goggles Link release + review.
- always restore, and say so when it is not confirmed.
- the firmware gate — #298 fixed it at 01.00.1400; the 1.7.1 channel keys versions per
  firmware incremental and 01.00.1600 is the main path with 01.00.1400 below it.
- bench only — the app never suggests flying; no power cycle inside a script.
- DISCLAIMER.md: provided "as is" without warranty (AGPL-3.0-or-later + MIT); used at your
  own risk; not made, endorsed or supported by DJI.

## 8. What happens while the normal screen stream is running

The goggles have one USB user, shared by the PC screen and the analog panel through one
`UsbSlot`. The PC screen's Start asks `pc_screen_gate()` first and is refused while the panel
holds the goggles (`analog_busy`), after a Try until a package `status` showed nothing
running (`after_try`), and on goggles carrying a Keep fact (`keep` / `power_cycle`, keyed per
goggles by the sha256 of their USB bus serial, never the serial). A Keep fact lets a window
start through only when it carries the person's yes to the P1 question (`pause_consent`, one
start); the launcher's coexist path then pauses Analog FPV until the next power-off, and a
console start never does. The full coexistence design — what the analog Permanent mode does
to the DJI UI, the read-only markers, the watchdog, the failure cases — is
`docs/wip/train-plan/171-analog-coexist.md`.

## 9. Test strategy

The module is tested without goggles: all 27 `tests/test_analog_*.py` files run on a plain PC
(`python -m pytest tests/test_analog_*.py`), which is what #298's "Tests run without goggles
(the analog scripts have `--dry`)" asked for. What they pin down, by area:

- **The channel** (`test_analog_channel.py`, `test_analog_release.py`): the Ed25519 signature
  over `shramko-analog-channel/1\n` + bytes, the JSON type and serial-order checks, the
  version zip's size + SHA-256 (a mismatch refuses and runs nothing), the built-in copy
  showing texts only, and the "Startable" gate (`entry.kind`/`protocol`, `adb_version`,
  the `writes` allowlist).
- **The runner contract** (`test_analog_runner.py`, `test_analog_package.py`,
  `test_analog_read.py`): one verb at a time through `--analog-run`, the `--json` output
  contract, the exit-code and last-line checks that decide *restored* vs *not restored*, and
  the `stop.request` file as the only stop path (never a kill).
- **The panel and its state machine** (`test_analog_panel.py`, `test_analog_wiring.py`,
  `test_analog_texts_1412b.py`): the consent box before every live start (`CONSENT_VERBS`),
  the read path, and the i18n texts the panel shows.
- **The coexistence gate** (`test_analog_coexist_1412c.py`, `test_analog_keep_per_goggles.py`,
  `test_analog_multi_goggles.py`, `test_analog_guard_*.py`): `pc_screen_gate()` refusals
  (`analog_busy` / `after_try` / `keep` / `power_cycle`), the Keep fact keyed per goggles by
  the sha256 of the USB bus serial, and the pause path.
- **The firmware gate and version facts** (`test_analog_e3t_172.py`,
  `test_analog_facts_1412b.py`, `test_analog_status_version_172d.py`,
  `test_analog_older_ours_172.py`, `test_analog_dead_end_172.py`,
  `test_analog_restore_needed_172.py`): the per-incremental firmware keys, the version
  reporting, and the dead-end / restore-needed paths.
- **The adversary cases** (`test_analog_adversary_7b.py`, `7f`, `7j`, `test_analog_review_*.py`,
  `test_analog_guard_any_state_d20.py`): the review adversaries from the 1.7.1 lane —
  tampered channel bytes, a wrong protocol, a state the verb does not expect, and the
  any-state guard.

The strategy for the remaining module-folder refactor (#298's structure) is the same: the 27
tests follow the move (their imports are updated to the `analog/` package), no test changes
behaviour, and the call-site list is checked by `test_analog_wiring.py` — so the refactor is
verified by the existing suite plus the wiring test, with no new test surface needed.

## What #298 still adds, if the owner wants it

The one point 1.7.1 did not take is #298's structure: the analog code sits as three files in
`gui/` (`analog_channel.py`, `analog_runner.py`, `analog.py`), not in one module folder, and
there is no single documented list of the places the app calls it. If the owner wants #298's
"one separate module folder" literally, the remaining work is a refactor — move the three
files into an `analog/` package, keep the `AnalogApi` + `pc_screen_gate` boundary, and add
the call-site list — with the 27 tests following the move. The pin, the interface, the
boundary, the restore reporting, the consent and the coexistence are already done by 1.7.1
and would not change.

## Recommendation

#298's goal — analog as one clean module with a pinned release, designed before code — is met
by the 1.7.1 Analog FPV panel; its signed channel is a strict improvement on #298's pin (a
new analog version needs no Goggles Link release). The owner can either close #298 as
fulfilled by 1.7.1, or keep it open for the single remaining piece (the module-folder
refactor + call-site list), in which case this design is its reviewed design of record.
