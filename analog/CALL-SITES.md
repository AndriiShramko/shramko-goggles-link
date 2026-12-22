# The analog module and where the app calls it (#298)

The analog function is one package at the repository root, `analog/`:

- `analog/__init__.py` — a thin marker; it imports nothing on purpose, so the hidden
  `--analog-run` child (`analog.runner`) never loads the panel or `gui.jsapi`.
- `analog/panel.py` — the program-facing boundary: `AnalogApi` (the jsapi `analog` namespace),
  `AnalogPage`, `pc_screen_gate()`, `pause_consent()`, `window_api()`, `closing()`, `set_active()`,
  `set_shutdown_hooks()`, `PANEL_STATE`.
- `analog/channel.py` — fetches and verifies the signed channel; downloads and checks the version
  package. The built-in copy is `analog/analog_channel_builtin.json` (+ `.sig`).
- `analog/runner.py` — runs one verb of a checked package in the program's own hidden `--analog-run`
  mode (`hidden_main`, `journal_live`, `default_base`, `default_lock_path`).

The rest of the program reaches analog only through `analog.panel`, and for the hidden mode and the
journal through `analog.runner`. No other module imports the package.

## App call sites

`shramko_goggles_link.py` (the launcher)
- the `--analog-run` dispatch, the first statement under `__main__`: `from analog.runner import hidden_main`.
- `_analog_run_live()`: `analog.runner.journal_live()` — is an analog step of this PC still running.
- `analog_gate()`: `analog.panel.pc_screen_gate(bus, ...)` — the console PC screen's gate.

`gui/host.py` (the window)
- `analog_panel()`: `analog.panel.window_api(emit=...)` — builds the window's Analog FPV panel.
- `analog_closing()`: `analog.panel.closing()` — every exit waits for an analog step.
- `wire_analog_shutdown()`: `analog.panel.set_shutdown_hooks(...)` — the write verbs hold the window open.

`gui/stream.py` (the PC screen session)
- `_analog_gate()`: `analog.panel.pc_screen_gate(bus, ...)` — the PC screen's Start asks the gate.
- `_pause_scope()`: `analog.panel.pause_consent(...)` — the session thread's P1 consent.

`gui/jsapi.py` (the pywebview JS API)
- `Desktop.__init__`: `analog.panel.set_active(...)` and `analog.panel.AnalogPage(...)` — the window's
  `analog` JS namespace.

`packaging/ShramkoGogglesLink-Setup.spec` (the build)
- `hiddenimports`: `gui._ed25519`, `analog.panel`, `analog.channel`, `analog.runner`.
- `ANALOG_DATAS`: the built-in channel copy rides in the bundle under `analog/`.

## Notes

- The downloaded analog package (`analog_cli.py`, protocol `menu-cli/1`) is never imported;
  `analog.runner` runs it as a child process.
- `analog/channel.py` imports `gui._ed25519`; `analog/panel.py` imports `gui.jsapi` lazily (for
  `AnalogPage`'s base class). Both stay in `gui/`.
- The tests import the package directly (`from analog import panel as an`, `channel as ch`,
  `runner as ar`); they are not app call sites.
