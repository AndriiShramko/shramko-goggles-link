# N3 blackbox shell: why v1.6.6-n3-test-1 did not start the listener, and the fix

Date: 2026-12-09. Lane: N3 USB activation (`--experimental-n3-adb`).
Testers: @koderkolyok (N3 `zv300`, fw `01.00.09.00`) and @Zethrus (N3, fw
`01.00.06.00`) both ran the pre-release **v1.6.6-n3-test-1** and both reported
**FAIL** with the same log:

```
[n3] stop command: ack 3
[n3] listener command: ack 3
[n3] 192.168.60.2:4444 did not answer in 20 s
[n3] the command port never answered. Is the PC on 192.168.60.1?
```

This note records what was wrong, what the working reference does, and what
changed in **v1.6.6-n3-test-2** so the next run starts on the first try.

## The short version

The command that starts the root shell on the goggles had a **stray single
quote**: `foo';(while true; do ...)` where it must be `foo;(while true; do ...)`.
The firmware runs the command through a shell, the unclosed quote is a shell
syntax error, so the `nc` listener on port 4444 **never started**. The DUML
frames were still acknowledged (`ack 3`), which is why the failure looked like a
network problem but was not. The fix aligns the command byte-for-byte with the
proven reference and adds the diagnostics that were missing.

## The root cause, in detail

The N3 activation uses the stock `dji_blackbox` external log-export entry point
as a root RCE. The wire format (cmd_set `0x19`, cmd_id `0x31`, dst `0x5D`) is
correct, and the payload is `01 02 00 <len> <command> 00`. The firmware handler
takes the command string and runs it as:

```c
snprintf(buf, 0x200, "busybox df | grep %s", <command>);
bb_misc_system(buf);            /* system(), uid 0, u:r:dji_services:s0 */
```

So the command string is appended after the `foo` dedup prefix and executed by
`/system/bin/sh`. The string is **not quoted by the handler** and **not
filtered**. That means:

- `foo;(while true; do ... done &)` — the `;` ends the `grep foo` probe, the
  listener loop runs. This is what the reference sends. **Works.**
- `foo';(while true; do ... done &)` — the `'` opens a single-quoted string
  that is never closed (there is no second `'` in the string). The shell reports
  *syntax error: unterminated quote*, `system()` fails, and **nothing listens on
  4444**. This is what v1.6.6-n3-test-1 sent. **Fails.**

The `ack 3` in the log is three DUML reply frames; the code counted them but did
not decode them, so it could not tell that the command itself had failed. That
is the second half of the problem: the failure was silent.

## What the proven reference does

[E420Z/DJI-GOGGLE-N3-ADB-ROOT-SHELL-APP](https://github.com/E420Z/DJI-GOGGLE-N3-ADB-ROOT-SHELL-APP)
is tested on a real N3 on firmware **0900** — the same firmware @koderkolyok
tested. Its `spawn_shell.py` (and `docs/ROOT-EXPLOIT.md`, which carries the live
proof) shows the working command and the reply codes:

- command prefix `foo;` (no quote), sender byte `0x0A`, dst `0x5D`,
  cmd_set `0x19`, cmd_id `0x31`, ack `0x40`;
- the listener looks `nc` up in the known locations and re-arms in a loop;
- reply codes: `00` = `system()` returned 0 (the command ran), `e8` = the
  `busybox df | grep` probe found no usable SD (the shell still ran), `e0` = no
  handler for that (cmd_set, cmd_id).

## What changed in v1.6.6-n3-test-2

`orchestrator/duml.py`:

1. **The stray quote is gone.** `N3_SHELL_CMD` now starts with `foo;` exactly as
   the reference does. A self-check asserts the prefix is a bare `foo;` and that
   `foo';` never reappears, so this regression is locked by a test.
2. **Sender byte `0x0A`**, matching the reference (was `0x2A`).
3. **`nc` lookup is robust**: `/system/xbin/busybox`, `/system/bin/busybox`,
   then `/system/bin/toybox`, in a re-arming loop — so it works whether the
   firmware ships busybox or toybox.
4. **`N3_STOP_CMD` is `foo;pkill -f 'nc -l'`**, which also kills the respawn
   wrapper, so a stopped listener does not come back.
5. **The replies are decoded and logged** (`describe_n3_replies`): the log now
   shows `ack=<byte> body=<hex>` for each blackbox reply, so a failure states
   what the goggles answered (`00`/`e8`/`e0`)instead of a bare count.

`orchestrator/n3_adb.py`:

6. **`/data/local/tmp` is created before the scripts are written**
   (`mkdir -p`), because it does not exist on some stock N3 firmware.
7. **`usb_adb.sh` sets `service.adb.root 1` and `service.adb.tcp.port 5555`**
   before switching the USB composition, as the reference does — otherwise adbd
   comes up as a non-root shell.
8. **`--stop` works after a successful activation.** It now goes over the command
   listener (TCP) rather than the DUML port, so it does not hit the
   "already in adb" refusal, and it restores the stock USB composition
   (`stop_revert.sh` kills the listener and its wrapper, then puts
   `rndis,mass_storage,bulk,acm` back).
9. The wake-up log prints the VID/PID in hex (`0x2ca3 -> 0x0020`).

## What is verified and what is not

- Verified on this PC: the DUML packet bytes (self-check + `tests/test_n3_adb.py`,
  18 tests) and the full repository test suite.
- **Not yet verified on hardware.** The next live check is @koderkolyok /
  @Zethrus running **v1.6.6-n3-test-2**. Expected on success: the log shows
  `listener command: ack=00 ...` (or `ack=e8 ...`, which still means the shell
  ran) and `192.168.60.2:4444` answers within the wait, then adb comes up.
- Firmware coverage: the reference is proven on `0900`. @Zethrus is on
  `01.00.06.00`; the blackbox handler is the same entry point, but if 0600
  behaves differently the reply codes in the log will say so.

## Read-only / volatility boundary

Nothing here writes to `/system` or `/vendor`. The listener, the USB composition
and the adb properties are all volatile: a power cycle returns the goggles to
stock. `--stop` (or a reboot) restores `rndis,mass_storage,bulk,acm`.