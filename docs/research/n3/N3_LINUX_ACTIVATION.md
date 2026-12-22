# Goggles N3: `--experimental-n3-adb` on Linux, firmware `01.00.09.00`

Research note, not a PR. Nothing in this note changes `orchestrator/`, adds a
launcher flag, or proposes merging anything. It answers the three things asked
for in [#112](https://github.com/AndriiShramko/shramko-goggles-link/issues/112):
the reuse map for a Linux activation path, the firmware-`01.00.09.00`-only
scope, and the two restore-to-stock facts. Everything below was run by the
owner on their own N3 (`zv300`), on `01.00.09.00`, on Bazzite (Fedora atomic)
with KDE Plasma on Wayland. No claim is made about `01.00.06.00`, `11.00` or
`13.00` — `11.00`/`13.00` are already known to hit the activation `d6` wall for
other testers (see `N3_D6_FW11_WALL.md`), and this note changes nothing about
that.

## 0. Reuse map

`orchestrator/n3_adb.py`'s DUML activation/revert protocol
(`spawn_shell`, `activate`, `push_script`, `one_shot`, `revert`,
`stop_and_revert`, `refuse_usb`, `run`) is plain Python stdlib and sockets.
Line numbers below are `main` at `d67417b` (unchanged through `f57ef92f`).
**None of it is Windows-specific.** The only platform gate is in two places:

- `open_link()` (line 484): `if sys.platform != 'win32': raise ActivationError(...)`.
- `in_adb_composition()` (line 467): `if sys.platform != 'win32': return False`.

Both exist only to open the N3's log-export control interface (`DUML_EPS =
(0x04, 0x85)`, MI_04) via the Windows libusb0-DLL family
(`_libusb0_dlls()`, line 447). The G3/Integra Linux launcher already opens a
different interface on the same device family without any driver install, via
`orchestrator/goggles_usb.py`:

- `Goggles._open_libusb1(wanted, ...)` (line 592): PyUSB's libusb-1.0 backend,
  finds the device by VID/PID (`2ca3:0020`) and opens whatever interface
  matches the endpoint pair passed in `wanted` — it does not care which
  endpoints, so pointing it at `n3_adb.DUML_EPS` instead of the bridge's
  endpoints opens the N3's log-export port the same way.
- `Libusb1Link` (line 229): the link object this returns exposes
  `.read(length, timeout_ms)` / `.write(data, timeout_ms)` / `.close()` —
  exactly the shape `spawn_shell()` already calls on whatever `link` it is
  given.
- `linux/70-dji-goggles.rules`: already matches `idVendor==2ca3 AND
  idProduct==0020`, which covers the N3's log-export composition (confirmed:
  this file, `docs/research/n3/GOGGLES_N3.md:151`, `N3_USB_NETWORK.md`). No
  driver install needed beyond this rule.

`ensure_host_ip()` (line 337) is also gated to Windows (`return 'SKIP'`
otherwise) and, on Windows, assigns `192.168.60.1/24` to the DJI adapter via
PowerShell when the host has no address there. Its own comment claims fw 09
DHCPs the host an address by itself; §2 below found that not to hold on Linux.

## 1. What this note actually ran, and what it changed

A local-only script (not in this repo, not proposed for it, described fully
in §3) replaced exactly two names at runtime — `n3_adb.open_link` and
`n3_adb.one_shot` — then called `n3_adb.run()` and `n3_adb.run(stop=True)`
unmodified. `refuse_usb()`, `activate()`, `spawn_shell()`, `push_script()`,
`revert()`, `stop_and_revert()` ran exactly as they exist in this repo, with
no logic changes.

**Activation succeeded end to end.** `spawn_shell()` armed the listener
(`stop command: ack=c0 body=e8`, `listener command: ack=c0 body=00`), all
three scripts pushed (`usb_adb.sh`, `stock_usb.sh`, `stop_root.sh`),
`usb_adb.sh` started detached, and `adb devices` showed the goggles present
and answering while this was in progress.

**`verify_adb()`'s own check gave a false negative on this platform** — see
§2.1. The activation itself was not affected; `adb devices` kept answering
the whole time `verify_adb()` was timing out.

**Revert succeeded end to end**, run through `n3_adb.run(stop=True)` →
`stop_and_revert()`, unmodified. Immediately after it ran: the RNDIS link
dropped and `adb devices` returned empty — the USB composition genuinely lost
the `adb` function, which is the whole point of `--stop`. A second, unrelated
activation (not this project's code) was then used purely to regain a shell
and read the aftermath; two checks that are not affected by that second
activation's own footprint confirm the revert did its job: `getprop
init.svc.dji_glasses` → `running` (the stock screen came back, the specific
thing `STOP_REVERT_SH`'s own check and `larynai`'s review of #235 were
concerned about), and no stray `nc` listener process survived.

Note what this does **not** test: `eyepiece_bridge` was never started in this
exercise. `--experimental-n3-stream` (and the bridge it deploys) is Windows-
only today, and this note's shim only drove `--experimental-n3-adb`/`--stop`.
`STOP_REVERT_SH`'s `busybox pkill -9 eyepiece_bridge` / `rm -f` handling of a
running bridge is therefore still unverified on Linux — it needs a Lane A
(stream-on-Linux) pass before that part of `--stop` can be called confirmed
here, which is exactly the follow-on scope this note is laying groundwork for.

## 2. Linux-specific findings

### 2.1 `verify_adb()` needs a different signal on Linux, not a different retry count

Flipping the USB composition rebinds every function in it, not just `adb` —
including RNDIS. That tears down and recreates the RNDIS network interface on
the host, which drops whatever address was manually assigned to it. `adb`
itself is a separate USB function in the same composition and needs no IP at
all, which is why `adb devices` kept answering throughout while `verify_adb()`
—which insists on round-tripping a `getprop` over the TCP listener at
`192.168.60.2:4444`—timed out on every poll after the composition flip began.

This points at two possible fixes, left for whoever answers the `#112`
architecture questions to choose between: re-run the host-IP assignment after
a composition flip is detected, or (simpler, and arguably correct on any
platform) have a Linux `verify_adb()` check plain `adb` reachability directly
instead of insisting on the RNDIS/TCP path for a condition that doesn't
actually depend on it.

### 2.2 The listener re-arm race is reproducible, and only partly guarded against

The N3's command listener is a one-shot `nc -l` rearmed by a wrapping shell
loop on the device. There is a short window after each connection closes
where nothing is bound yet. `activate()`'s own comment already names this
race for its "id" check, which gets 3 retries with a 0.5 s backoff
specifically because of it. **No other `one_shot()` call in the sequence has
any retry** — `push_script()`, `run_detached()`, and the per-poll calls inside
`verify_adb()`'s own loop all call it bare. On this hardware, the very next
call after the "id" check — `push_script()`'s first command — hit
`ECONNREFUSED` from this exact race, reproducibly, 3/3 attempts, before any
retry was added on the test side.

Whether this is Linux-specific (different host TCP teardown timing exposing a
window Windows happens not to hit) or a device-side timing issue that could
affect Windows too under the right conditions is not established by this
note — it was only ever observed via the retry-free code path, never on
Windows. Worth checking either way.

### 2.3 `ensure_host_ip()`'s comment does not hold on Linux, and the fix point is narrower than "assign once"

The host does not get an address on `192.168.60.x` automatically on this
firmware/OS combination — contrary to the comment at line 337. A manual `ip
addr add 192.168.60.1/24 dev <iface>` (after `ip link set <iface> up`) is
required, **and it must be reapplied after any USB composition flip**, not
just once at the start of activation — see §2.1. This also corroborates, on a
different firmware, the independent passive observation in
`N3_USB_NETWORK.md` (fw `01.00.06.00`): "the Ubuntu-side interface had no IPv4
or IPv6 address... NetworkManager reported it managed but disconnected."

### 2.4 Interface identification should be by USB topology, not by name or string

The interface on this host enumerates as `enp0s20f0u4` — a systemd
predictable name carrying no DJI-specific string. The parent USB device's
vendor/product id (`2ca3:0020`) is the reliable match, the same selector the
access udev rule already uses — not the interface name, and not any product
string (the goggles' RNDIS function does not expose one usable for this).

### 2.5 NetworkManager actively fights a manually-assigned address on this interface

Recurring "IP configuration was unavailable" / "deactivating connection"
notifications tore down the manually-assigned address repeatedly. A second
udev rule, matched the same way as the access rule, stops this without
assigning anything itself:

```
SUBSYSTEM=="net", ATTRS{idVendor}=="2ca3", ATTRS{idProduct}=="0020", ENV{NM_UNMANAGED}="1"
```

Scope note for whoever picks this up: this matches `2ca3:0020` broadly, which
also covers the G3/Integra's RNDIS interface when one is connected. Fine on
this owner's machine (N3 only), but worth narrowing (by MAC OUI, or by USB
port path) before treating it as something G3/Integra users get by default,
in case that interface is relied on differently there.

### 2.6 The udev access rule is durable

`linux/70-dji-goggles.rules` has been installed on this machine for several
weeks and is still in effect — not a one-time `setup.sh` artifact that needs
redoing.

## 3. What had to be monkeypatched to get this far, in full

For the maintainer to decide whether, or how, any of this becomes Lane B's
real code — not a request to merge either patch as shown here. Both were
applied to a local, unpublished script, not to this checkout; `n3_adb.py`,
`goggles_usb.py` and every function named above are byte-for-byte what's in
this repo.

1. **`n3_adb.open_link`** replaced with a function that calls
   `goggles_usb.Goggles._open_libusb1(wanted={n3_adb.DUML_EPS})`, takes
   `.links[0]`, and calls `.open()` on it. This is the whole patch for
   opening the DUML port on Linux — it is the same call the G3/Integra
   Linux path already makes, pointed at different endpoints.
2. **`n3_adb.one_shot`** wrapped with a retry loop (10 attempts, 0.4 s apart)
   around the original implementation, to survive the race in §2.2. Every
   internal caller resolves `one_shot` by name at call time
   (`globals()['one_shot']`), so this one substitution covered
   `push_script()`, `run_detached()`, and `verify_adb()` as well as the
   existing "id" check, with no other code touched.

No other function was modified, wrapped, or bypassed. `refuse_usb()` ran with
its real check logic, given an explicit `usb=[('local-test', 'zv300')]`
instead of asking Windows' `winpnp` for the device list — the safety
behaviour (exactly one DJI device, identified by name) is untouched, only the
source of the device list differs, the same way it would differ on any
non-Windows platform.

The script itself is not included in this note and was never proposed for
this repo; happy to share it directly if it's useful for comparison while the
`#112` architecture questions (reuse `_open_libusb1()` vs. a separate N3
path; `ip addr add` vs. detect-and-report; one shared "strategies tried"
helper vs. two) are settled.

## 4. Scope and what this note does not claim

- One tester, one machine, one firmware (`01.00.09.00`). No claim about any
  other N3 firmware, any other distro, or X11 instead of Wayland.
- This repo's code (`n3_adb.py`, `--stop`) is the only activation method behind any claim in §1 or §2
  about what that code does. One exception, stated in §1: after `--stop`, a second,
  unrelated activation (not this project's code, not proposed for this repo) was
  used only to regain a shell and read the aftermath. It is evidence of the
  revert's result, not about `n3_adb.py`'s own behaviour.
- Nothing here is a PR. `refuse_usb()`'s safety behaviour, the
  `--experimental-n3-*` flag gating, and `device_profiles`'s `refused` gate
  for the N3 video bridge are all unchanged and not discussed as open
  questions.
