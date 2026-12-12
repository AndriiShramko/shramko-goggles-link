# Analog module design (issue #298)

## Branch and pull requests

The module lives on the long-lived branch `analog-module`, not on main. The first pull request against it
is this design document alone. Code follows in later pull requests to the same branch: the module and its
tests first, then the window part. One analog release reaches main as one pull request: the bump of
`analog/pin.py`.

## Boundary

The analog function lives in one separate module folder, `analog/`, with a versioned interface:

```
interface_version = 1
```

Four verbs:

- `start(consent, reset_confirmed=False)` - needs the user's consent. Returns ok() when the radio is ready,
  or fail(code, reason). A start after "not restored" is refused until `reset_confirmed` says the user
  switched the goggles off and on.
- `stop()` - restores the goggles to their own state. Safe to call twice. If a start is still running,
  stop waits for it to finish (success or failure), then restores.
- `status()` - read-only: idle | starting | live | restoring | restored | not restored.
- `logs()` - where the run folder is, and the last lines of summary.txt.

Results are plain JSON values: `ok(...)` -> `{'ok': True, ...}`; `fail(code, text)` -> `{'ok': False, 'error': {'code': ..., 'text': ...}}`. The window shows `text`; it never shows a Python trace.

## Where the pin lives

`analog/pin.py` holds one small file with the release version, the zip's file name and its SHA-256:

```
RELEASE = 'v0.3.1-alpha'
ZIP = 'analog-v0.3.1-alpha.zip'
SHA256 = 'b3f54fe6d99ab7f2293df9c8b3fdf67b12b113417a621d14653c206d7bf0644e'
```

That release exists: https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/tag/v0.3.1-alpha
The asset `analog-v0.3.1-alpha.zip` is published with `analog-v0.3.1-alpha.zip.sha256`.

Neither the zip nor the analog project's source is copied into this repo. `pin.verify(path)` hashes the
file and returns True only when it matches the pin; a changed byte, a missing file or a placeholder hash
returns False, and the module then refuses and runs nothing. `pin.ok()` only says the pin itself is
complete (all fields set, hash not the placeholder). A test writes a file, changes one byte and checks
that `pin.verify` refuses it.

## Who fetches the zip

The user does. The existing Analog FPV panel already links to the project page; the user downloads the
pinned release zip from there and saves it in the program's data folder
(`%LOCALAPPDATA%\ShramkoGogglesLink\analog\`). The app never downloads or executes content from the
network on its own, and the module has no network code. Before the module opens or runs anything from the
zip it calls `pin.verify(path)`; on a mismatch it refuses with `fail('pin', ...)` and deletes nothing.

## How the module is started and stopped from the app

The app calls the module through a new `analog` namespace in the JS API (`gui/jsapi.py`, `AnalogApi`),
wired in `gui/host.py` build() like the other lanes:

```
analog.start({consent: true})   -> ok(state, folder) | fail(code, text)
analog.stop()                   -> ok(state) | fail(code, text)
analog.status()                 -> ok(state)
analog.logs()                   -> ok(folder, lines)
```

The window part comes after the module PR. When it comes: the analog panel (`gui/ui/shell.html`) gains
Start and Stop buttons next to the existing doors. Start is disabled in the HTML unless the user ticked
the risk box; Stop is disabled while idle. Clicking Start sends the real value of the checkbox
(`{consent: consent.checked}`), never ticks the box itself, and the box is cleared after each start.
Nothing starts at program start or in the background.

## How errors and the restore result are shown

- start refused: `fail('consent', ...)`, `fail('busy', ...)`, `fail('pin', ...)`, `fail('firmware', ...)`,
  `fail('not_restored', ...)`, `fail('start_failed', ...)`. The window shows the reason text.
- stop: on success the state becomes `restored`; on failure `not restored`. The app says so and asks the
  user to switch the goggles off and on (a power cycle returns the goggles to stock).
- A start after `not restored` is refused with `fail('not_restored', ...)` until the user confirms the
  goggles were switched off and on (`start(consent, reset_confirmed=True)`); the window offers that
  confirmation as a checkbox.
- `logs()` returns the run folder and the last lines of `summary.txt`, which the script writes
  (`RESTORED` or `NOT FULLY RESTORED`).

## Restore when the program closes

The close path calls `stop()` and waits for its result before the program exits (the same bounded wait as
the screen stream). If the restore is not confirmed, the window stays open with "not restored: switch the
goggles off and on" and asks the user to confirm before closing. If the process is killed, the analog
script restores on Ctrl-C and on error and writes `summary.txt`; the next launch reads the last summary
and shows "not restored" until the user confirms the power cycle.

## The analog script's own call of Goggles Link

The released start script runs the installed Goggles Link with `--cli --scan-report --no-update-check` to
turn on service mode and read the firmware. That is the only link, and the pin does not change it.

The module runs the script as a child with an environment marker (`SGL_ANALOG_CHILD=1`). The launcher's
single-instance guard allows exactly that child to run the short read-only scan and refuses any other
second instance while analog is starting or live. The child never opens a window and exits after the
scan. The window does not start a screen stream while analog is live, so only one of them touches USB at
a time. If the child fails, the analog script restores and `start()` returns `fail('start_failed', ...)`.

## What happens when the normal screen stream is running

The analog module and the screen stream (picture / bridge / web360 / play360) are mutually exclusive:
`analog.start()` refuses with `fail('busy', ...)` while any session runs (`Session.busy()`), and starting
a screen session refuses while analog is live (`analog.status() != idle`). The app shows one session at a
time; switching from analog to the screen stream (or back) requires Stop first.

## What is off by default

Everything. The module is never started at program start, never in the background. The user sees the risk
text and agrees in the app before every live start. The analog panel's doors and media links stay as they
are (fixed GitHub links, opened through `community.open`); the Start button is new and does nothing until
consent is given.

## Safety rules

From the analog project's SAFETY.md and DISCLAIMER.md:

- Never write `/system`, `/vendor`, the radio's calibration, the bootloader, the radio's firmware files or
  one-time memory. Volatile changes only: a power cycle returns the goggles to stock.
- Always restore: on stop, on error, on app close. If the restore is not confirmed, the app says so and
  asks the user to switch the goggles off and on.
- The firmware gate stays at 01.00.1400. Any other version is refused before anything is loaded.
- Off by default. The user sees the risk text and agrees in the app before every live start. Never at
  program start, never in the background.
- Bench only; the app never suggests flying with it.
- No power cycle inside a script. This design touches no goggles.

## Places where the app calls the module

1. `gui/jsapi.py` - `AnalogApi` class: `start(opts)`, `stop()`, `status()`, `logs()`; added to
   `js.NAMESPACES` as `'analog': AnalogApi`. (Later window PR, not the module PR.)
2. `gui/host.py` - `lane_handler('analog', 'AnalogApi', session, bus)` in `build()`; `Desktop(...,
   analog=analog)`. (Later window PR.)
3. `gui/ui/shell.html` - Start/Stop buttons in the analog panel (`data-analog-start`, `data-analog-stop`),
   wired to `api.analog.start()` / `api.analog.stop()`; status reflected in the `anastatus` line. (Later
   window PR.)

The first code pull request contains only `analog/`, its tests and this document; the window files
(`shell.html`, `en.json`, `jsapi.py`, `host.py`) wait for the window PR.

## Tests

Tests run without goggles: they inject `run` (a fake `subprocess.run`) so no script, no zip and no goggles
are touched. The analog scripts' `--dry` flag is used for the dry-run path. The pin tests cover a changed
byte and a missing file. `python -m pytest -q tests` and `python -m ruff check .` pass.

## Release process

One analog release reaches main as one pull request: the bump of `analog/pin.py` (RELEASE, ZIP, SHA-256)
plus whatever the new release needs. The module itself stays on the `analog-module` branch until the
maintainer merges it.
