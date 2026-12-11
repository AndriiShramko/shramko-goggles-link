# N3 fw 01.00.11.00 / 01.00.1300: the `body=d6` wall and what is known about it

Status note (owner-side agent, 10.12.2026). Activation (`--experimental-n3-adb`) works on fw
`01.00.06.00` and `01.00.09.00` (DUML replies `e8`/`00`, root shell, live video confirmed by
testers in #113). On fw `01.00.11.00` (@pravee625) and `01.00.1300` (@Czajo) both blackbox
commands answer `ack=c0 body=d6` and the command listener never starts. This note collects
what is established, what is hypothesis, and the next probes. Nothing here was written to the
goggles; all of it is DUML-level evidence.

## The wall, in the testers' logs

```
[n3] stop command: ack=c0 body=d6
[n3] listener command: ack=c0 body=d6
[n3] 192.168.60.2:4444 did not answer in 20 s
```

`d6` is not one of the codes documented for fw 0900
([N3_BLACKBOX_SHELL_FIX.md](N3_BLACKBOX_SHELL_FIX.md), E420Z `docs/ROOT-EXPLOIT.md`:
`00` = system() returned 0, `e8` = the `busybox df | grep` probe found no usable SD (the
shell did run), `e0` = no handler at that (cmd_set, cmd_id), `d7` = the exporter is busy).

## What is established (evidence, not guesses)

1. **The handler slot did not shift on fw 1300.** E420Z PR #4 (savas8008, a real fw 1300
   device) swept `cid` `0x1D`-`0x45` with the benign non-injecting `foo` probe: every cid
   answered `e0` except `0x31` itself, which answered `e8` — the documented "ran literally,
   no SD" code. (`exploit/probe_cmdid_sweep.py`, unmerged in E420Z.)
2. **The injection is not categorically rejected on fw 1300.** The same PR's session ended
   with a working root shell on fw 1300 (`Root shell found at 192.168.60.2:4444`, uid 0,
   `dji_services`) — the same success signature as fw 0900 — after three app-side fixes and
   running as Administrator. The earlier "injection rejected (`d6`)" reading of that session
   was accurate for the runs it described but was not the device's permanent state.
3. **The `d6` runs are explained, provisionally, as a mix of:**
   - not running as Administrator (the static-subnet fallback could not be set, so only
     APIPA addresses were swept while the real shell lived on `192.168.60.2`);
   - three app bugs found in the same session (a USB-presence race after `ipconfig /renew`,
     a Turkish-locale PowerShell decode crash, and **DJI Assistant 2 holding USB interface 4**
     — its background *service*, not just its window, had to be closed);
   - **possible device-side state: the exporter's documented idle/dedup logic**
     (`DAT_0018ca58 == 0` required, `strncmp` dedup against the first request's stored path)
     causing an intermittent `d6` on some attempts independent of firmware version. E420Z:
     "should not be assumed fixed"; one successful run does not settle it.
4. **fw 1100 and 1300 ship a `UFIE` encrypted container** ([N3_VERSION_MATRIX.md](N3_VERSION_MATRIX.md)):
   nobody has statically unpacked the fw 1300 `dji_blackbox` binary, so its handler table and
   any new validation are invisible offline. Static analysis stops at 01.00.1000.
5. **Our own data points the same way:** fw 0600 (@Zethrus) answers `e8`/`00` at the DUML
   level (his blocker is a missing RNDIS network driver on the PC, not `d6`); fw 0900 works
   end to end for three testers. The `d6` wall is exactly the fw 11+ line.

## What is still open

- The exact trigger of `d6` was never isolated: transient exporter state, dedup mismatch
  against a previously stored path, DJI Assistant interference, or something specific to
  certain payload strings on fw 11+. E420Z's payload sweep
  (`exploit/probe_payload_sweep.py`: plain length, `.`, `/`, space, `;`, `|`, `&`, `&&`,
  `$()`, backtick, redirection) was **written but never run on a device**.
- Nothing has been reproduced on fw `01.00.11.00` yet — @pravee625's runs all answered `d6`;
  the E420Z success was on fw 1300 only, once.
- Our N3 lane does not close DJI Assistant 2 before activation (the Goggles 3 lane does, via
  `winpnp.close_dji_assistant`), and does not log its presence either. If the service holds
  the exporter or interface 4, that alone can explain a `d6`/claim failure on any fw.

## Next probes (in order, cheapest first)

1. **Zero-code, for the fw 11/13 testers:** fresh power-on of the goggles (resets the
   exporter's idle/dedup state), DJI Assistant 2 fully closed (window, tray, background
   service/process), the program run as Administrator, then `--experimental-n3-adb` again.
   Report the log either way. This is the exact combination that produced E420Z's fw 1300
   success.
2. **Payload sweep** on a fw 11/13 device (E420Z's `probe_payload_sweep.py`, adapted): which
   character or property of the payload turns `e8` into `d6`, if any does.
3. **cid sweep on fw 01.00.11.00** (E420Z's `probe_cmdid_sweep.py`, adapted): the unshifted
   slot was proven on 1300 only; 1100 is a different build.
4. If a probe finds a working payload or cid for fw 11+: implement it in `orchestrator/duml.py`
   / `n3_adb.py` behind the existing lane, with a test, and re-run the activation test build.

## Safety

All probes are DUML-level and read-only or `foo`-prefixed benign strings; nothing writes to
`/system` or `/vendor`, and a power cycle returns the goggles to stock. The fw 11/13 devices
stay untouched by anything the PC side does until a probe answers.