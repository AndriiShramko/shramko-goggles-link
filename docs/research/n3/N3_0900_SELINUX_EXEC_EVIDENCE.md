# N3 firmware `01.00.0900`: live SELinux evidence for the receiver `Permission denied` (issue #441)

> This is a record of version 1.8.6. Since then the PC screen on the N3 is in beta on firmware `01.00.0900`:
> see [docs/n3-firmware.md](../../n3-firmware.md).

Community hardware report, 2026-12-24. It continues the investigation opened in
[#441](https://github.com/AndriiShramko/shramko-goggles-link/issues/441) (part of
[#112](https://github.com/AndriiShramko/shramko-goggles-link/issues/112)) beyond the
USB host-address step that
[PR #443](https://github.com/AndriiShramko/shramko-goggles-link/pull/443) addresses.
These are observations from one owner's goggles, not reproduced on the maintainer's
bench; the N3 stays unsupported and experimental
([docs/n3-firmware.md](../../n3-firmware.md),
[docs/warnings.md](../../warnings.md#dji-goggles-n3-experimental-tools)).

## Setup

| Item | Value |
| --- | --- |
| Program | Shramko Goggles Link 1.8.6 (`ShramkoGogglesLink-Setup-1.8.6.exe`) |
| Goggles | DJI Goggles N3, `zv300`, firmware `01.00.0900` (allowed by the gate) |
| PC | Windows 10 Home 22H2 build 19045, Intel HD Graphics 620 (no NVIDIA) |
| Command | `--experimental-n3-stream --n3-firmware=01.00.0900 --n3-encoder=qsv-zc` in an elevated PowerShell |
| Result | root command channel up, receiver copied with SHA-256 `ae4ce595…49eb`, receiver failed to start; FFmpeg / `qsv-zc` never reached |

With administrator rights the host-address step succeeded (`192.168.60.1/24` on the
DJI adapter), so this is what happens **after** the step described in #441.

## The exact failure

From the program log:

```
[n3] command channel: uid=0(root) gid=0(root) groups=0(root) context=u:r:dji_services:s0
[n3] launching the receiver (zero /vendor writes): /data/local/tmp/shramko-n3/n3_video0_rx
[n3] the receiver exited before it listened: nohup: exec /data/local/tmp/shramko-n3/n3_video0_rx: Permission denied
```

From `dmesg` / `logd.auditd` on the same goggles:

```
avc: denied { execute } for pid=2192 comm="nohup" name="n3_video0_rx"
 dev="mmcblk0p22" ino=73 scontext=u:r:dji_services:s0
 tcontext=u:object_r:system_data_file:s0 tclass=file permissive=0
```

Read-only checks on the goggles:

- `id`: `uid=0(root) gid=0(root) groups=0(root) context=u:r:dji_services:s0`
- `getenforce`: `Enforcing` (`1`)
- `/data`: `/dev/block/mmcblk0p22 on /data type ext4 (rw,seclabel,nosuid,relatime,discard,nodelalloc,data=ordered)` — **no `noexec`**
- receiver file: `-rwxr-xr-x`, label `u:object_r:system_data_file:s0`

So the file has execute bits and the filesystem permits execution; SELinux denies
`{ execute }` to the `u:r:dji_services:s0` domain of the stock-RNDIS command channel
introduced by [decision 3 of the 181-n3 lane](../../wip/181-n3-gate.md)
(bug B-063: the USB-composition switch caused Windows Code 28 and
`usb80236.sys` / `RNDISMP6.sys` blue screens).

## Attempts made on this device (all denied)

| Attempt | Exact response from the goggles |
| --- | --- |
| `chcon u:object_r:system_file:s0 <receiver>` | `avc: denied { relabelto }` (`scontext=u:r:dji_services:s0`, `tcontext=u:object_r:system_file:s0`) |
| `mount -o remount,exec /data/local/tmp` | `/data/local/tmp` is not a mount point; `/data` is already without `noexec` |
| `setenforce 0` | `avc: denied { write }` for `comm="setenforce" name="enforce" dev="selinuxfs"` |
| `/system/xbin/su 0 ...` (`u:object_r:su_exec:s0` present) | `id` still reports `context=u:r:dji_services:s0`; no domain transition |
| `setprop ctl.start adbd` / `service.adb.tcp.port 5555` (USB composition unchanged) | `adbd` runs, no TCP listener on port 5555 in `/proc/net/tcp`, `adb connect` fails; audit shows `scontext=u:r:su:s0` denied `{ write }` to `u:r:adbd:s0`'s log socket |
| `runcon u:r:shell:s0` / `echo u:r:shell:s0 > /proc/self/attr/exec` | `avc: denied { setexec }` |
| copy receiver to `/tmp` (`u:object_r:dji_services_tmpfs:s0`) | `avc: denied { execute }`, `tclass=file permissive=0`, `dev="tmpfs"` |
| copy receiver to `/cache` (`u:object_r:cache_file:s0`) | `avc: denied { execute }`, `tclass=file permissive=0`, `dev="mmcblk0p20"` |

No method reached TCP port 5572, so the video sender never started.

## What this means, and what is not proven

- The reference [OpenN3Display](https://github.com/nitinbngowda/OpenN3Display)
  (GPL-3.0-or-later, commit `38f6c0d`) uses the same receiver binary
  (rebuilt byte-for-byte here; see
  [decision 5 of 181-n3-gate](../../wip/181-n3-gate.md)), but launches it from
  `adb shell` after activating ADB with a USB-composition switch. Our no-composition
  channel only provides `u:r:dji_services:s0`, which on `01.00.0900` is denied
  execution of `system_data_file`, `dji_services_tmpfs` and `cache_file`.
- **Not proven:** whether another SELinux domain or file label on `01.00.0900` would
  allow executing our own receiver without changing the USB composition, or whether
  a safe code change can reach it. No `/system` or `/vendor` write was attempted,
  and no firmware policy was modified.
- **Not affected by PR #443:** that PR only gets past the host-address step; without
  administrator rights on this device the run would stop earlier, with administrator
  rights it reaches the `Permission denied` shown above.

## Safety state after the tests

The DJI screen was restored (`setprop dji.glasses_service 1`), the copied receiver
and our scratch folder were removed, and the port 4444 listener was closed. SELinux
remained `Enforcing` throughout (`setenforce 0` was always denied); nothing was
written to `/system` or `/vendor`. A power cycle returns the goggles to stock state.
