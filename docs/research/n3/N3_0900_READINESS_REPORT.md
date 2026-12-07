# N3 readiness report on firmware 01.00.09.00 (community run, #7)

First run of `--experimental-n3-report` on a real DJI Goggles N3, by
[@koderkolyok](https://github.com/koderkolyok), posted in
[#7](https://github.com/AndriiShramko/shramko-goggles-link/issues/7#issuecomment-7493849055).
These are his findings. They are not reproduced on the project side, and N3 stays
unsupported and experimental: the report only reads, and it concludes nothing
beyond the lines it read.

## Setup (his words)

- DJI Goggles N3 (`zv300`), firmware `01.00.09.00` (stock), Windows 11 Pro build 26200,
  Shramko Goggles Link 1.6.4.
- He opened a temporary root adb himself before the run (his method, not part of this
  project) and power-cycled the goggles afterwards; he checked them back in stock mode
  (no adb device, no extra USB interface, port 4444 closed).

## What the report read

| Check | Read on his N3 | Meaning for the Goggles 3 install |
| --- | --- | --- |
| `tmp_dir`, `tmp_free` (22, 23) | `ls -lad /data/local/tmp`: No such file or directory | the Goggles 3 watchdog and logs live in `/data/local/tmp`; it does not exist on this stock firmware |
| `glasses_svc` (16) / `glasses_ps` (17) | `getprop init.svc.dji_glasses` = `running`, while `ps -A` (240 lines) shows no `dji_glasses` | the install stops and restarts `dji_glasses`; why `ps` does not list it is open |
| `selinux`, `selinux_file` (6, 7) | `getenforce` and `cat /sys/fs/selinux/enforce`: Permission denied, even as uid 0 | the SELinux state could not be read |
| `vendor_dm`, `vendor_ro`, `vendor_free` (18, 19, 21) | `/dev/block/mmcblk0p15` on `/vendor`, ext4, `ro`, not a dm device, 124 812 KB free | same as Goggles 3 |
| `acct` (20) | `/acct` is a cgroup mount with `cpuacct` | same as Goggles 3 |
| `libs`, `glasses_bin`, `glasses_rc`, `busybox`, `linker`, `net_tcp` | the five DJI libraries, `/system/bin/dji_glasses`, `dji_glasses.rc`, `/system/xbin/busybox`, `linker64`, `/proc/net/tcp` present | same as Goggles 3 |
| `model` (1) | `e3t_zv300` | differs, as expected: the install refuses anything but `e3t_zv902` |
| `firmware` (5) | no `getprop` value of the `NN.NN.NNNN` form | unknown |

Totals printed by 1.6.4: 19 same as Goggles 3, 4 differs, 5 unknown.

## Two parsing bugs he found, fixed

1. `context` (11) said DIFFERS: `id` on his N3 is longer than 200 characters, and the
   report cut the line inside `context=u:r:su:s0`. The judge now parses the whole line;
   the printed line stays short.
2. `cpu` (4) said unknown: a 5.x kernel lists `processor : 0` per core first, and the
   report read that line. The `CPU architecture` line now wins wherever it is.

Tests: `tests/test_n3_report_issue7.py` with his answers in
`tests/fixtures/n3_report/koderkolyok-n3-0900.json`. With these answers the fixed report
reads both checks as same as Goggles 3. That is a test on his printed answers, not a new
run on goggles.
