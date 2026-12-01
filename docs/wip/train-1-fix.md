# Train 1 fix stage (t1-a side): D3, D4, D5, D9 from `train-1-g8.md`

Branch `train-1`, base `9c7882b`. Evidence: `U:/Temp/goggles-video/train-1/fix/`.

## Status

- [x] D3 (b7a1c18, b25f7fd) Cause: `selinux_permissive` returned at once when `getenforce` already said
  Permissive, so no address was recorded and `restore_enforcing` had nothing owed; second cause seen
  live: this Goggles 3 has no `NN.NN.NNNN` version property (`ro.dji.build.version` = 10.00.62.24,
  `05-getprop-version.txt`), so the table never applies and the search looked only for enforcing=1.
  Fix: `_adopt_permissive` (rule 4 address, search in the permissive shape, 4-byte pre-read must be
  0x01000000) makes the restore owed; else `unrestorable` -> RECOVERY via `warn` to the console
  (launcher stop hook now passes `warn=say`). Tests `tests/test_stock_restore.py` (NEG OK vs 9c7882b
  and vs b7a1c18). Live: run Q 15:56 (old loop detection) printed RECOVERY and stayed permissive (the
  honest path, `03-runQ.console.txt`); run Q2 15:58 from Permissive ended `Enforcing`, `/vendor` ro,
  stock dji_glasses (`06-`, `07-after-runQ2.txt`); `--uninstall` 15:59 from Enforcing wrote permissive
  once and set it back (`08-`, `09-after-uninstall.txt`).
- [x] D4 (b7a1c18, b25f7fd) Cause: the inject loop and its dji_glasses with our deleted loader mapped
  stayed running (`01-state-before.txt`), so `remount,ro` failed. Fix `restore_stock_ui`: kill -9 the
  loop (found with a shell `case`: toybox grep finds nothing in /proc cmdline, live), TERM then KILL the
  dji_glasses with our maps, `start dji_glasses` (the init service, `02-service.txt`), wait for a
  dji_glasses without our maps; in stop_receiver (quit), in uninstall before remount rw, and in deploy
  when an earlier receiver runs (run Q showed deploy's ro failing for the same reason). Live: Q2 from
  the G8-like state (loop + injected + a stock one) -> deploy ro confirmed, quit -> `ro`, one stock
  dji_glasses ppid 1 with 0 natartos maps; uninstall -> `ro`.
- [x] D5 (b7a1c18) Cause: the pid file was kept while its loop lived (always, see D4). Fix: removed by
  `restore_stock_ui` after the loop is killed; uninstall's `ls` read-back includes it. Live: absent
  after Q2 and after --uninstall (`07-`, `09-`).
- [ ] D9 two DJI devices with one USB serial: nothing may pick the device by serial or instance id

## Findings

- 15:50 read-only (`01-state-before.txt`, `02-service.txt`): after G8's --uninstall, `dji_glasses`
  pid 27002 has ppid 26511 = `sh /vendor/natartos/inject.sh` (the respawn loop, also the pid in
  `natartos_inject.pid`), maps `/vendor/natartos/natartos_loader.so (deleted)` and the mods, and has
  `LD_PRELOAD=/vendor/natartos/...`. `init.svc.dji_glasses` = `stopped`. Stock service
  (`/system/etc/init/dji_glasses.rc`): `service dji_glasses /system/bin/dji_glasses -g -f`, `disabled`,
  `user root`, started by `on property:dji.glasses_service=1`. inject.sh did `stop dji_glasses` and runs
  the same binary with the same arguments as root in its loop. So D4 and D5 have one cause: uninstall
  never ends the loop (the pid file is kept "while its loop lives") and the loader stays mapped.

## Open notes for the lead

- `notices.UNINSTALL_DONE` (t1-c text) still says SELinux permissive lasts until power-off; after D3 it
  is set back (or RECOVERY is printed). Needs a t1-c text change.
- `KNOWN_BUILDS` key `01.00.1400` never matches this goggles' properties; the product always uses the
  structural search here (one match at 0x17B6648 every time). Recorded, not changed.
- Live D4 for `--uninstall` started *while* a loop runs was not run (would need a killed run); the same
  `restore_stock_ui` ran live from that state in Q2's deploy and quit.

## Cost notes
