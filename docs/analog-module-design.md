# Analog module design (issue #298)

## Boundary

The analog function lives in one separate module folder, `analog/`, with a versioned interface:

```
interface_version = 1
```

Four verbs:

- `start(consent)` - needs the user's consent. Returns ok() when the radio is ready, or fail(code, reason).
- `stop()` - restores the goggles to their own state. Safe to call twice.
- `status()` - read-only: idle | starting | live | restoring | restored | not restored.
- `logs()` - where the run folder is, and the last lines of summary.txt.

Results are plain JSON values: `ok(...)` -> `{'ok': True, ...}`; `fail(code, text)` -> `{'ok': False, 'error': {'code': ..., 'text': ...}}`. The window shows `text`; it never shows a Python trace.

## Where the pin lives

`analog/pin.py` holds one small file with the release version, the zip's file name and its SHA-256:

```
RELEASE = 'v0.3.1'
ZIP = 'analog-fpv-link-v0.3.1.zip'
SHA256 = '<64 hex chars>'
```

Neither the zip nor the analog project's source is copied into this repo. The module checks the hash before it opens or uses the zip. A mismatch means: refuse and run nothing. `pin.ok()` is False when the hash is the all-zeros placeholder or any field is empty; the first real release replaces the placeholder with the actual SHA-256. One analog release reaches main as one pull request: the pin bump.

## How the module is started and stopped from the app

The app calls the module through a new `analog` namespace in the JS API (`gui/jsapi.py`, `AnalogApi`), wired in `gui/host.py` build() like the other lanes:

```
analog.start({consent: true})   -> ok(state, folder) | fail(code, text)
analog.stop()                   -> ok(state) | fail(code, text)
analog.status()                 -> ok(state)
analog.logs()                   -> ok(folder, lines)
```

The analog panel (`gui/ui/shell.html`) gains Start and Stop buttons next to the existing doors. Start is disabled unless the user ticked the risk box; Stop is disabled while idle. Clicking Start shows a consent line (the risk text from SAFETY.md / DISCLAIMER.md) that the user must accept before every live start; nothing starts at program start or in the background.

The console equivalent is `--analog-start --accept-risk` and `--analog-stop`, each refusing without consent.

## How errors and the restore result are shown

- start refused: `fail('consent', ...)`, `fail('busy', ...)`, `fail('pin', ...)`, `fail('firmware', ...)`, `fail('start_failed', ...)`. The window shows the reason text.
- stop: on success the state becomes `restored`; on failure `not restored`. The app says so and asks the user to switch the goggles off and on (a power cycle returns the goggles to stock).
- `logs()` returns the run folder and the last lines of `summary.txt`, which the script writes (`RESTORED` or `NOT FULLY RESTORED`).

## What is off by default

Everything. The module is never started at program start, never in the background. The user sees the risk text and agrees in the app before every live start. The analog panel's doors and media links stay as they are (fixed GitHub links, opened through `community.open`); the Start button is new and does nothing until consent is given.

## Safety rules

From the analog project's SAFETY.md and DISCLAIMER.md:

- Never write `/system`, `/vendor`, the radio's calibration, the bootloader, the radio's firmware files or one-time memory. Volatile changes only: a power cycle returns the goggles to stock.
- Always restore: on stop, on error, on app close. If the restore is not confirmed, the app says so and asks the user to switch the goggles off and on.
- The firmware gate stays at 01.00.1400. Any other version is refused before anything is loaded.
- Off by default. The user sees the risk text and agrees in the app before every live start. Never at program start, never in the background.
- Bench only; the app never suggests flying with it.
- No power cycle inside a script. This design touches no goggles.

## What happens when the normal screen stream is running

The analog module and the screen stream (picture / bridge / web360 / play360) are mutually exclusive: `analog.start()` refuses with `fail('busy', ...)` while any session runs (`Session.busy()`), and starting a screen session refuses while analog is live (`analog.status() != idle`). The app shows one session at a time; switching from analog to the screen stream (or back) requires Stop first.

## Places where the app calls the module

1. `gui/jsapi.py` - `AnalogApi` class: `start(opts)`, `stop()`, `status()`, `logs()`; added to `js.NAMESPACES` as `'analog': AnalogApi`.
2. `gui/host.py` - `lane_handler('analog', 'AnalogApi', session, bus)` in `build()`; `Desktop(..., analog=analog)`.
3. `gui/ui/shell.html` - Start/Stop buttons in the analog panel (`data-analog-start`, `data-analog-stop`), wired to `api.analog.start()` / `api.analog.stop()`; status reflected in the `anastatus` line.

## Tests

Tests run without goggles: they inject `run` (a fake `subprocess.run`) so no script, no zip and no goggles are touched. The analog scripts' `--dry` flag is used for the dry-run path. `python -m pytest -q tests` and `python -m ruff check .` pass.

## Release process

One analog release reaches main as one pull request: the bump of `analog/pin.py` (RELEASE, ZIP, SHA-256) plus whatever the new release needs. The module itself stays on the `analog-module` branch until the maintainer merges it.
