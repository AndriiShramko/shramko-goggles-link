# Train GUI, lane B — Watch DeoVR 360, Goggles table, Goggles 2 / Integra, N3

Branch from `train-gui`. Contracts: `gui/jsapi.py` (`GogglesApi`, `Session`, `WEB360_TARGETS`, `DEOVR_COUNT_PATH`),
plan sections 2, 6, 9, 11. **Touches the goggles: an adversary reviews this lane** (no new path to the service-mode
handshake, bridge only after an explicit click + risk box, no combination the console refuses). Every session goes
through lane A's `Session.run_session`; this lane never starts threads, adb or USB itself.

## Entry points (v1.5.0)
- Devices: `orchestrator/winpnp.py: list_goggles()`, `pick_device()`, `goggles_name()`, `known_goggles()`;
  `orchestrator/device_profiles.py: lookup()`, `dispatch()`, `BRIDGE_FLAG`, `SUPPORTED_TEXT`;
  `shramko_goggles_link.not_goggles3_text()`, `--goggles <name>`.
- web360: `shramko_goggles_link.WEB360_FLAGS`; `eyepiece_pc.parse_args` (`--web360`, `--web360-fov`, ...),
  `web360_check()`, `web360_prepare()`, `web360_stop()`; `eyepiece-pc/web360/session.py: start_url()`,
  `deovr_utm()`, `Web360Session`; pose `stats['pose']`.
- 360 file: `shramko_goggles_link.play360_option()`.
- Bridge: `shramko_goggles_link.bridge_path()`, `bridge_import_stop()`, `NOT_WITH_BRIDGE`;
  `orchestrator/bridge_goggles2.py: EXPERIMENTAL_NOTICE`, `wait_for_device()`, `Reporter`, `load_upstream()`,
  frozen refusal (`FROZEN_TEXT`, D7).
- N3: `orchestrator/n3_report.py: CONSENT`, `shramko_goggles_link.n3_report_mode()`.
- Site counter: `shramko-drony-bydgoszcz/api/server.py: _go()` (`/go/deovr`), `record_deovr()`.

## Owned files
`gui/goggles.py`; `gui/ui/screens/goggles.html`, `video360.html`; `tests/test_gui_goggles.py`,
`tests/test_gui_web360_args.py`, `tests/test_gui_bridge_gate.py`. Spec / installer / bridge bundle: request to the
lead in `## Status` (lead 24 decision 3).

## Stages
- **B0 bridge in the installed program** (lead 24 decision 2; before B3) — request the lead's spec/installer
  change: goggles-bridge at the pin with its GPL-3.0 note bundled, `load_upstream` from the bundle with the same hash
  check, frozen refusal removed, bundled ffmpeg for the bridge. Done: live run of the BUILT installer on the Integra.
- **B1 device table** — `devices()`, `select()`; rows by bus name, the two `2ca3:0020` devices told apart. Done:
  `test_gui_goggles.py` with two synthetic PnP nodes (Goggles 3 + Integra): receiver / bridge rows, N3 refused,
  read-only (no open, no packet).
- **B2 Watch DeoVR 360** — `watch_web360(target, fov)` → `run_session('web360', ['--web360=deovr', ...])`, YouTube and
  address alike; one GET to `/go/deovr?from=goggles-app&v=<version>`, not followed, failure ignored (decision 1);
  `pose()` + yaw/pitch indicator on `video360.html`; `play360(path)`. Done: `test_gui_web360_args.py` — options equal
  the console's for `--web360 deovr` / `--web360-fov 90`; web360 + play360 and web360/play360 + bridge refused as
  the console refuses them; the count GET built exactly, never followed.
- **B3 Goggles 2 / Integra button** — `start_bridge(risk_ack)`; `EXPERIMENTAL_NOTICE` shown; Virtual Flight hint.
  Done: `test_gui_bridge_gate.py` — no ack → nothing called; ack → options exactly
  `['--experimental-bridge'] (+ ['--goggles', X])`; never with web360/play360.
- **B4 N3 report** — `n3_report(risk_ack)` behind `n3_report.CONSENT`. Done: no ack → nothing called.

## Live checks (lead, G8)
5. Watch DeoVR 360 → our browser on the streamed monitor, the view turns with the head, yaw/pitch moves; close the
   window → browser gone, display mode back; the click counted on the site.
6. Goggles 3 + Integra plugged: two rows by bus name; choosing one touches nothing on the other.
7. Integra with the risk box, from the BUILT installer → Virtual Flight stream; without the box nothing sent.
After each: SELinux Enforcing, `/vendor` ro, none of our processes.

## Status
Worktree `C:/dev/ggl-wt/gui-b`, branch `gui-b` from `origin/train-gui` d9f7d62.

- [x] B0 code: already on `train-gui` from t4-c b3 (39708ec) + r22 M1 (4838dd7): spec block `# --- goggles-bridge
  (begin) ---` (bundle_datas = loader's manifest check, imports read with ast), `load_upstream` / `manifest_path`
  from the bundle when frozen, `bridge_goggles2` in hiddenimports, frozen refusal (FROZEN_TEXT / D7) gone,
  `find_ffmpeg` takes the bundled ffmpeg.exe first, `--selfcheck` bundle line; licences in `packaging/licenses/`
  (`goggles-bridge-LICENSE.GPLv3.txt`, `goggles-bridge-SOURCE.txt`). No spec change was needed from lane B.
- [x] B0 no-flag Integra text: `not_goggles3_text()` for every device the flag would send to the bridge path
  names it and the experimental path (window button, console `--experimental-bridge`), still nothing sent.
  zv900/zv901 by USB name: "identified as a DJI Goggles Integra by its USB name"; no model in the name (code None
  = Goggles 2 / Integra layout; OUR Integra reports `e3t-5VPDKCA00399NQ`, so this is the case users hit):
  "identified as a DJI Goggles 2 / Goggles Integra by its USB layout". N3 and other named models keep the 1.4.0
  text. Launcher edit by the lead's B0 instruction. Tests `tests/test_gui_bridge_gate.py` (B0 part, 5 tests), NEG
  OK on origin/train-gui; launcher/bridge/n3 tests 362 passed.
- [x] B0 build from 5d28b53: `U:/Temp/goggles-video/gui-b/build/dist/ShramkoGogglesLink-Setup-1.5.0.exe`,
  59488285 bytes, SHA-256 `b98fb6971d9193b9290fe688d7cc25e2cd87d36a03e3a8632ce3d616fa3703f0`. Build Python
  `venv313-build` (PyInstaller 6.22.3, no pywebview: `--gui` left out, console path only), env
  `SHRAMKO_FFMPEG=C:/dev/shramko-goggles-link/installer-out/dist/ShramkoGogglesLink/_internal/ffmpeg.exe` (Gyan 9.1
  essentials, sha256 ed8f66cb…, `h264_nvenc` + `ddagrab` checked on that file), `SHRAMKO_GOGGLES_BRIDGE=
  C:/dev/ggl-wt/integra-live/_upstream/goggles-bridge` (HEAD f153064 = PINNED_COMMIT, clean), adb from
  `C:/dev/_tools/platform-tools`; `python -m PyInstaller --noconfirm --clean --distpath <build>/dist --workpath
  <build>/work packaging/ShramkoGogglesLink-Setup.spec`, 36 s, log `build/build.log`.
- [x] `--selfcheck --experimental-bridge` of the built exe (Integra `e3t-5VPDKCA00399NQ` plugged, not opened):
  `PASS  goggles-bridge in this build: 21 files match the manifest of f153064`, bundled ffmpeg PASS
  (h264_nvenc), `PASS  DJI driver 5.0.0.7 on MI_04`, `selfcheck: PASS`, rc 0 (`build/selfcheck-bridge.txt`).
  Plain `--selfcheck`: `UNSUPPORTED MODEL`, rc 1, as pinned (`build/selfcheck-plain.txt`).
- [ ] B0 done-test (lead): live run of the built exe with `--experimental-bridge` on the Integra.
- Open for the lead (not changed, tests pin it): the plain `--selfcheck` FOUND line for a Goggles 2 / Integra still
  says "this version works with DJI Goggles 3 only" (`test_int_pr73_order.FOUND_G2`, `test_bridge_launcher:183`
  pin the no-flag selfcheck as 1.3.1); pointing it at the path too needs the lead's call.
- [x] Lane A merged (`gui-a` bd261bc, merge d76114a): `GogglesApi(session, emit)` built by `host.lane_handler`.
- [x] B1–B4 API `gui/goggles.py` (`GogglesApi`, `device_rows`, `web360_options`, `send_count`, `web360_live_pose`):
  tests `test_gui_goggles.py` (9), `test_gui_web360_args.py` (B2), `test_gui_bridge_gate.py` (B0 5 + B3/B4):
  **44 passed**; NEG on origin/train-gui (`--files gui/goggles.py`): **NEG OK** (39 failed, 5 passed = the B0 tests,
  launcher not swapped).
- [ ] Screens `goggles.html`, `video360.html`; spec lane B block.

Not changed on purpose: `refuse_service_mode` (an Integra that answers the identity request after PnP said
'unknown'): `dispatch` keeps such a device on the receiver path even with the flag, so pointing it at
`--experimental-bridge` would mislead.

## Cost notes
- B0 (lane B worker 1): most turns went to finding that B0's code was already on train-gui (39708ec) and that the
  real Integra's bus name has no model (`e3t-<serial>`), which forced a second text pass and rebuild. Cheaper: the
  lane plan should say "B0 code landed in t4-c b3; left = build + selfcheck + text" and quote the real bus name.
