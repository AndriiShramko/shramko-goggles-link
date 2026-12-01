# Train 1 fix stage (t1-a side): D3, D4, D5, D9 from `train-1-g8.md`

Branch `train-1`, base `9c7882b`. Evidence: `U:/Temp/goggles-video/train-1/fix/`.

## Status

- [ ] D3 quit / error exit / --uninstall end with enforcing also when the run started permissive
- [ ] D4 --uninstall leaves /vendor rw (injected dji_glasses keeps the deleted loader mapped)
- [ ] D5 --uninstall leaves /data/local/tmp/natartos_inject.pid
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

## Cost notes
