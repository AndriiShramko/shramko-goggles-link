# T1-A goggles-guard: nothing reaches the wrong goggles, everything can be undone

Branch `t1-a-goggles-guard` from the T1 contract commit. Read `00-common.md` first (file ownership,
contracts 1-3 and 5, device-safety rules). Requirements: R16, R18, R20 (refusal part), R30 (community guards).

## Entry points (f27650e)

| What | Where |
|---|---|
| Service mode loop, "Trying anyway" on non-Goggles-3 | `shramko_goggles_link.py` `reach_service_mode` (lines 529-541) |
| Launcher main, deploy call, stream args, no stop at exit | `shramko_goggles_link.py` `main` (568-644), `run` (683) |
| USB open picks the first `2ca3:0020` | `orchestrator/goggles_usb.py` `Goggles.open` (301; PID at 310, 350), `detect` (417) |
| Enable and the 16-candidate scan | `goggles_usb.py` `enable` (439), `_run_enable` (456); `orchestrator/duml.py` `candidates` (104), `MODELS` (161) |
| Goggles list, bus name | `orchestrator/winpnp.py` `list_goggles` (222), `_bus_name` (121), `goggles_name` (256), `mode` (320) |
| WinUSB bind by English entry name (fails on German Windows, issue #7) | `winpnp.py` `bind_winusb` (403; name match near 460) |
| Hard kill of DJI Assistant | `winpnp.py` `close_dji_assistant` (588) |
| SELinux write | `orchestrator/deploy_goggles3.py` `SELINUX_ADDRS` (33), `find_selinux_state` (136), `selinux_permissive` (184) |
| remount, push, chmod 777, inject, bridge start | `deploy_goggles3.py` `deploy` (221-260) |
| Manifest without `inject.sh`, never checked | `goggles-mods/dist/SHA256SUMS.txt` |
| Community code to adapt (read as data, rewrite, keep authorship) | Zethrus branch `explore-goggles-n3-video-port`: `orchestrator/device_profiles.py`, multi-device refusal and tests; IIIEBA fork: `verify_dist`; Timon-sys issue #7: driver match by INF not by name |

Authorship: one commit per adopted idea with `Co-authored-by: <login> <id+login@users.noreply.github.com>`
(ids in the GitHub recon note: Zethrus 8649594, IIIEBA 2098273, Timon-sys 179922313).

## Stages

1. **Device registry** (by spec). New `orchestrator/device_profiles.py`: zv902 supported, service mode
   allowed; zv901, zv900 path `bridge`, service mode never, supported False; zv300 refused with link
   to issue #7; unknown refused. `duml.MODELS` imports from it.
   Ready: `tests/test_device_profiles.py` asserts lookup for all five cases.
2. **Refuse before enable** (by spec). In `reach_service_mode`: after `detect`, `lookup(device_id)`;
   not `service_mode_allowed` -> `Fatal` with model name and what is supported, nothing sent. Remove
   the candidate scan from `_run_enable` (keep only the documented 0x64 packet; scan only behind env
   `SHRAMKO_DEV_ENABLE_SCAN=1` and only for zv902). Extend `scripts/simulate_waiting.py` with scenes
   `n3_refused` and `integra_refused`.
   Ready: both scenes print the refusal and the fake device records zero enable packets.
3. **Pick the right device** (think). `Goggles.open(bus_name=None, port=None)`; `list_goggles` returns
   all DJI nodes; launcher picks the one whose identity is zv902; with two zv902 it asks for
   `--goggles <bus name>`. Decide how the libusb0 and WinUSB backends map a node to a handle
   (instance id path) and write the decision here.
   Ready: simulate scene `two_dji_devices` (Integra first in the list) opens the Goggles 3 node;
   read-only live check: `--selfcheck` lists both devices with model and does not open Integra.
4. **SELinux guard** (think). Table `KNOWN_BUILDS = {firmware: address}` (1400: 0x17b6648; second
   address: find which build it belongs to from git log, else keep it as "table, unverified").
   Unknown build: `find_selinux_state` must give exactly one match; read 4 bytes before write,
   expect `0x01000100`/`0x01000000`; after write read back byte +1 == 0; otherwise write it back and
   refuse. Every refusal writes a read-only report (firmware, match count, address) to the log for
   issue #6-style reports. Add `--scan-report` (read-only, never writes) for volunteers.
   Ready: `tests/test_deploy_guard.py` with `tests/fake_adb.py`: zero matches, two matches, wrong
   bytes, read-back mismatch -> no write call recorded; known build -> exactly one write call.
   Live read-only: `SHRAMKO_SELINUX_SCAN=1 --scan-report` on the laptop Goggles 3 returns one address
   equal to the table.
5. **Verity, space, model gate before remount** (by spec). Before `remount,rw /vendor`: `mount` line of
   `/vendor` must not be a `/dev/block/dm-*` device and `ro.product.device` must be `e3t_zv902`;
   `df /vendor` free >= size of payload + 1 MB. Else refuse.
   Ready: fake adb tests for dm device, wrong product, low space -> no remount call.
6. **Verified atomic push** (by spec). Add `inject.sh` to `SHA256SUMS.txt`; `verify_dist()` before push
   (IIIEBA idea); push to `<name>.tmp`, `sha256sum` on goggles, `mv`; skip files whose hash already
   matches. Replace `chmod 777` on our dirs with 755 (dirs) and keep `/data/local/tmp` as is.
   Ready: fake adb test: tampered local file -> no push; remote hash mismatch -> no `mv`.
7. **Stop and uninstall** (think). `stop_receiver(adb)` (contract 3): stop bridge (`fb_stop` path of
   `inject.sh`), restart `dji_glasses` without `LD_PRELOAD` if that is what `inject.sh` started, then
   restore enforcing only if this session wrote it and the address passed stage 4. Decide from
   `goggles-mods/dist/inject.sh` whether restarting stock `dji_glasses` live is safe; if not proven,
   leave it and print `notices.RECOVERY` (power-cycle). New `--uninstall`: stop, remount rw,
   `rm -rf /vendor/natartos`, remove our files in `/data/local/tmp` (`eyepiece.*`, `fb_*`,
   `natartos_inject.log`, pid files; list them), `sync`, read back with `ls`, print `notices.UNINSTALL_DONE`.
   Check what `usb_away.sh` on the laptop goggles is (read-only `cat`) and record it; do not delete it.
   Ready: fake adb test of the exact command list; live gate G8 items 4-6.
8. **Health read** (think). `read_health(adb)` (contract 2): find read-only sources for SoC/panel
   temperature and battery (`/sys/class/thermal/*/temp`, `/sys/class/power_supply/*`, `dumpsys` if
   present) on the laptop goggles; thresholds from a 10-minute live baseline (warn = baseline + 10 C,
   stop = baseline + 20 C or the first trip point found in `thermal_zone*/trip_point_*`, whichever
   is lower; battery warn 15 %, stop 7 %). Write the chosen paths and numbers here.
   Ready: fake test for parsing; live read returns numbers within 2 s.
9. **PC side** (by spec). `bind_winusb` matches the INF entry by hardware id / section, not by the
   localized description (Timon-sys). `close_dji_assistant`: `WM_CLOSE` first, wait 5 s, then terminate.
   Launcher: print `notices.BANNER` at start; before the first deploy on this PC show
   `notices.FIRST_RUN` and require typing `yes` (stored in `%APPDATA%\ShramkoGogglesLink\consent.json`,
   never sent); `--about` prints `notices.ABOUT`. Wire `args.on_stop`, `args.health_probe`.
   Ready: simulate scene `first_run_consent`; unit test of INF matching with a German-named sample.

## Negative control

For each new test: `python -X utf8 "$HOME/.claude/skills/limit-safe-work/scripts/neg_control.py" --repo C:/dev/shramko-goggles-link --ref f27650e --files <changed sources> -- python -X utf8 -m pytest -q tests/<test file>`
must print `NEG OK`. For the simulate scenes the same with `scripts/simulate_waiting.py` as command.

## Live gate items for the lead (G8)

1. Integra unplugged or proven skipped by stage 3. 2. Deploy on Goggles 3, picture for 10 min.
3. Health numbers in the log every 10 s. 4. Quit: bridge stopped, `getenforce` = Enforcing, or the
recovery text was shown. 5. `--uninstall`: `ls /vendor/natartos` fails, our `/data/local/tmp` files gone.
6. Power-cycle, deploy again from scratch, picture returns.

## Status
- [ ] 1 registry  - [ ] 2 refuse  - [ ] 3 pick device  - [ ] 4 SELinux guard  - [ ] 5 verity/space
- [ ] 6 verified push  - [ ] 7 stop/uninstall  - [ ] 8 health  - [ ] 9 PC side

## Cost notes
