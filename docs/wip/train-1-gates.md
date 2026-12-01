# Train 1 (release 1.3.0) gates, integrator run 2026-12-01

No push, no tag, no release, no deploy. No live run: no program start against the goggles, no USB
open, no adb against a device (owner on the Goggles 3, Integra on the same USB).

## Merges (all --no-ff, no conflicts)

| Commit | What |
|---|---|
| `b5a67de` | merge `t1-a-goggles-guard` (tip `5ccb524`) |
| `2d373c1` | merge `t1-b-stream` (tip `506bd3c`) |
| `4a7890f` | merge `t1-c-texts` (tip `e1ccf0b`) |
| `dd0be17` | `__version__ = '1.3.0'`; `packaging/licenses/ffmpeg-SOURCE.txt` records the ffmpeg that ships |

Release order (00-common.md) done up to step 4 "full check"; the live gate, tag `v1.3.0`, GitHub
release, `goggles-release.json` and the site deploy are NOT done (push/publish/live, out of scope).

## Gates on `dd0be17` (`python -X utf8 scripts/gates.py --base origin/main`, Python 3.13.3, ruff 0.17.6)

| Gate | Result |
|---|---|
| G1 DUML | PASS rc 0: `duml self-check OK; enable packet 550e04662a1b112740076401349d` |
| G2 sender | PASS rc 0 (3.3 s, libx264, 300 frames) |
| G3 waiting scenes | PASS rc 0 (162 s), includes `first_run_consent` scene |
| G4 unit tests | PASS rc 0: `124 passed` |
| G5 lint | FAIL rc 1: 251 findings (base `020b345`: 241). No ruff config in the repo; ruff 0.17.6 defaults. Per file vs base: `eyepiece_pc.py` 28 -> 35, `health.py` (new) 7, `tests/test_annexb.py` 1, `tests/test_deploy_guard.py` 1 (t1-b/t1-a); `deploy_goggles3.py` 18 -> 14, `winpnp.py` 23 -> 22, launcher 77 -> 76, `notices.py` 1 -> 0. New ones are style rules only (UP031, C408, RUF100, BLE001, RUF007, RUF059); with `--isolated --select E4,E7,E9,F` the repo has 13 |
| G6 injection scan | PASS rc 0: 0 hard, 5 notices (`.github/workflows/ci.yml`, `AGENTS.md`, `AGENT_SETUP.md`, `CLAUDE.md`, `llms.txt`); all changed only by this train's own commits `020b345`, `1cd2fc8`, `482ab18`, no foreign input |
| LINKS | PASS: 0 missing relative links |

## G7 build (on `dd0be17`)

- Builder: `scripts/build_onefile.ps1`, Python 3.11.9 (Store), PyInstaller 6.12.0, pyusb 1.3.1, Pillow 11.1.0.
  `SHRAMKO_ADB_DIR=C:/dev/_tools/platform-tools`.
- ffmpeg: extracted with PyInstaller's `CArchiveReader` from
  `ShramkoGogglesLink-Setup-1.2.0.exe` (79 members, one `ffmpeg.exe`), nothing downloaded.
  - SHA-256 `ed8f66cb877087a96f5bbb40a2944f0e764f2ad8870d5cb647360d912e62bc07`, 110590976 bytes
  - `ffmpeg version 9.1-essentials_build-www.gyan.dev Copyright (c) 2000-2026 the FFmpeg developers`
  - configure has `--enable-gpl --enable-version3`, `nonfree` count 0.
  - The licence note of t1-c named the dev-laptop ffmpeg 7.1; fixed in `dd0be17` to the shipped 9.1 build.
- Output: `installer-out/onefile-dist/ShramkoGogglesLink-Setup-1.3.0.exe`, 53531671 bytes,
  SHA-256 `01567556d76bd27854f3457314caa2795bfe2e67b9a90720338c618be0a2fac4`.
- Bundle listing (42 members): `ffmpeg.exe` (same SHA-256 as above), `adb.exe`, `AdbWinApi.dll`,
  `AdbWinUsbApi.dll`, `goggles-mods/dist/*` (7 files incl. `SHA256SUMS.txt`), `licenses/` with
  `LICENSE-AGPL-3.0.txt`, `NOTICE.txt`, `PLATFORM-TOOLS-NOTICE.txt`, `THIRD_PARTY.md`,
  `ffmpeg-COPYING.GPLv3.txt`, `ffmpeg-SOURCE.txt`.
- `exe --version` -> `1.3.0`, rc 0. `exe --about` prints the 1.3.0 about text.
- `exe --selfcheck --goggles NO-SUCH-DEVICE` (fresh `APPDATA`), rc 0, `selfcheck: PASS`: PASS ffmpeg
  (h264_nvenc, h264_amf, h264_qsv, libx264), PASS adb 1.0.41 (`adb version` only), PASS receiver files.
  Why the `--goggles` name: the Goggles 3 is on USB in ADB mode (read-only PnP check), and plain
  `--selfcheck` would call `goggles_usb.Goggles.open()`; a name that matches nothing makes
  `winpnp.list_goggles()` return no nodes (checked first from source: `nodes 0 mode absent`), so no
  USB device was opened. The PnP-only lines listed both DJI devices (Goggles 3 and a non-Goggles-3).
- Frozen consent prompt: `echo no | exe --goggles NO-SUCH-DEVICE` with an empty `APPDATA` -> shows the
  first-run text, `Problem: Nothing was changed on the goggles: the first-run notice was not
  accepted.`, rc 1, no consent file written. (t1-a "console consent prompt in the frozen build".)
- Simulation scenes: the plan has them only against the source (G3 monkeypatches the launcher); no
  scene in the plan targets the exe, so none run against it.

Result: G7 PASS (build, bundle listing, selfcheck), with the USB-open line of selfcheck not exercised.

## Review findings, checked in the merged code

- t1-a device-safety adversary (`C:/dev/ggl-wt/review/test_t1a_adversary.py`, 6 tests that passed
  while a path was open): pointed at the merged tree, 6 failed = all 6 paths closed. Five fail on the
  open-state assertions (devmem write on non-zv902, fb_stop on non-zv902, permissive left after a
  launcher failure / Ctrl+C / uninstall refusal). The Integra-first test fails because `find_goggles`
  now calls `product_of` (getprop) instead of trusting `adb devices -l`; the reviewer's fake has no
  getprop, so the call hit a non-existent `adb-not-run` binary (nothing ran). Closed by code reading
  (`deploy_goggles3.py` `find_goggles`) and `tests/test_deploy_guard.py` zv901/zv900 cases.
- t1-a review fixes (1)-(6) are in the merged code; contract 2/3 wiring now meets t1-b:
  launcher sets `args.on_stop = stop_once`, `args.health_probe = read_health(adb)` and calls
  `stop_once()` in its own `finally`; `eyepiece_pc.run` calls `on_stop` in `finally` and polls
  `health_probe`; `stop_receiver` clears `receiver_started` and `selinux_wrote`.
- t1-b review fix (health state in the 3 s stats line): present (`eyepiece_pc.py` stats tail
  `| health ...`).
- t1-c review fix (UNINSTALL_DONE without the stock-state claim; 'stock state' banned): present;
  grep of `stock state|fully reversible` in `notices.py`, README, `docs/warnings.md` = 0.

## Open

1. G5 FAIL: 251 ruff findings, 10 more than base; no committed ruff config (lanes' request to lead).
2. t1-c stage 7 F4 (site download without e-mail) not done: needs `api/server.py` change in the site
   repo, then `EMAIL_OPTIONAL=true`. Site branch not deployed.
3. Reviewer reports for t1-b and t1-c are not on disk (only their inputs); their findings were checked
   only through the fix commits, so a finding without a fix commit would not be seen here.
4. Not verified live (G8): Integra in ADB mode reports non-e3t_zv902; USB serial in bus name equals
   adb serial; stop hook on a real quit and on a stream drop/reconnect (on_stop runs per round, then
   redeploy); DJI Assistant 2 closes on WM_CLOSE; heat pause frame; idle-dim pose threshold;
   `--selfcheck` USB-open line.
5. Minor: `--selfcheck --goggles <name that matches nothing>` prints "goggles: not connected right
   now" instead of "no device with that name".

## Cost notes

- Integrator run: most turns went to finding a Python with PyInstaller (only the Store Python 3.11
  has it; `-I` hides its user site) and to making `--selfcheck` USB-safe while the goggles are
  plugged in. Cheaper: ENV.md naming the build Python, and a `--selfcheck --no-usb` flag.
