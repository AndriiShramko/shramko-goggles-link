# 187-n3-whole — the DJI Goggles N3 PC screen, taken whole from OpenN3Display v0.6.3

Lane `lane/187-n3-whole`. BASE = origin/train-187. Rules: `.claude/skills/goggles/references/no-device.md`,
`one-button.md`. Reference (read only): OpenN3Display a5dc3e0, tag v0.6.3, GPL-3.0-or-later (nitinbngowda).

Goal: our one-button N3 start on firmware 01.00.0900 does, step for step, what OpenN3Display v0.6.3 does,
with one button and nothing installed by hand (no Zadig). Release 1.8.7 waits for this lane.

## READY FOR ADVERSARY a78f71bc
Handed to the independent code adversary (second pass; first pass was NO SHIP, all three blockers fixed
below). The chain is proven faithful to v0.6.3 by the twin + negative control; the receiver is
byte-identical to v0.6.3; the window button runs the new chain (not the old n3_video0/n3_adb path and
not Zadig); the "N3 not supported" window texts are gone. What a device would still prove (on-wire
developer-enable and the actual picture) is in "NOT proven" below — that is the hardware field step
(no-device rule 4), not a code gap.

### Adversary NO SHIP (head 949982bc) — all three fixed in a78f71bc
- B1 (fresh machine showed a Zadig instruction): the launcher now builds the RealN3Device and runs
  `enable_developer_access()` BEFORE anything opens MI_04, so WinUSB is bound (one Windows "Yes", never
  Zadig) before the first open; the Keep pre-flight and the chain share that one prepared device (enable
  is idempotent). `open_link`'s final error no longer names Zadig/libusb0. No user-reachable path ends in
  an install instruction. Proof: tests/test_n3_fresh_machine.py (unbound driverless MI_04 → WinUSB bound,
  no Zadig/libusb0/admin/address text; NEG OK on the old Zadig message).
- B2 (button hardcoded rndis-tcp → admin/typed address): run_screen defaults to usb-adb (D1) and reuses
  the prepared device; every "run as Administrator" / "set 192.168.60.1/24 by hand" line in
  n3_adb.ensure_host_ip is removed. fw 0900 DHCPs the address (no prompt); older fw gets one Windows
  "Yes", never a typed address.
- B3 (guard allowlisted the N3 lane with '*'): removed the N3 wildcards; scripts/one_button_guard.py now
  scans n3_adb/n3_screen/n3_transport with no exceptions (0 violations).
- Twin gap: tests/test_n3_screen_twin.py now compares our session-ADB enable (D2) to v0.6.3's
  enable_adb_session — both turn root ADB on, ours never writes sys.usb.config (B-063), bring-up
  transcript pinned.

## Status
- [x] S0 step table (this file) — committed fea56b5e
- [x] S1 port + hardware adapter
      - receiver rebuilt byte-for-byte from v0.6.3 source (e782bdf8 == their shipped binary).
      - orchestrator/n3_screen.py = the faithful v0.6.3 chain, fully injectable; check_compat enforces the
        firmware gate before the first display change.
      - orchestrator/n3_transport.py = the real-hardware DevicePort: binds WinUSB on MI_04 ourselves, opens
        the control channel over that WinUSB driver (n3_adb.open_link WinUSB-first), root adb over the stock
        RNDIS link, v0.6.3 receiver, shell/push/forward over deploy_goggles3.Adb, encoder/ffmpeg over
        eyepiece_pc. Committed 94d28c7a (adapter+wiring), 336dc410 (WinUSB control channel).
- [x] S1 button wiring: shramko_goggles_link.n3_stream_mode runs n3_transport.run_screen (the new chain),
      not the old n3_video0/n3_adb path. GUI (gui/goggles.py, gui/jsapi.py) already routes through the
      launcher flag; the N3 button stays visible always. Firmware gate first; then the launcher builds the
      RealN3Device and runs enable_developer_access() (binds WinUSB BEFORE the first MI_04 open, a78f71bc),
      then the Keep pre-flight over that adb, then the chain reuses the same device. The DJI screen is given
      back on every exit. Covered by tests/test_n3_button_wiring.py + tests/test_n3_fresh_machine.py.
- [x] S2 strict twin + negative control — 44afce25; the twin now has literal usb-adb AND rndis-tcp
      transcripts (every command, order, wait, check); neg_control NEG OK (old n3_video0 path lacks the
      hallmarks). Receiver separation pinned (tests/test_n3_receiver_separation.py).
- [x] S3 (driver/permission states) — b842ca79 (7 states + one-button-law BANNED-phrase check).
- [x] S5 window texts — 21f63de4: en.json + 14 languages + shell.html defaults + inline fallback + faq.html;
      no window text calls the N3 "not supported (yet)"; firmware 01.00.0900 named; other firmware -> firmware
      page. Non-English NEEDS NATIVE CHECK (list below).
- [x] GUI wiring test — tests/test_n3_button_wiring.py.
- [ ] HARDWARE field step (the only thing left, needs an N3): see NOT proven.
- S4 release gate folded into S2's twin+neg-control gate; S6 dropped by coordinator.

## Decisions (agent, with reason)
- D1. Transport default = **usb-adb** (v0.6.3's own default, "plug and play"): the video is forwarded over
  the adb link to 127.0.0.1:5572, so it needs no address of its own — no admin, no typed IP for the picture.
  The control adb still runs over the stock RNDIS link (the proven n3_onebutton bring-up); the PC's address
  on that network is DHCP'd by the goggles on fw 0900 (no prompt) and, on older firmware only, set after one
  Windows "Yes" (never a typed address, never administrator). rndis-tcp (video straight to 192.168.60.2:5572)
  stays as the fallback. (First pass defaulted to rndis-tcp and so hit the admin/address prompt — adversary
  MAJOR 2; fixed in a78f71bc.) The twin covers both transports strictly.
- D2. Developer access is the **proven analog bring-up** (open the control channel, then root adb over TCP on
  the stock RNDIS link), NOT a `sys.usb.config` toggle. The USB composition is never changed, so bug B-063
  cannot recur. (Earlier S0 text proposed the sys.usb.config toggle; that was dropped for the proven,
  no-composition-change path.) NOT re-run on our hardware — see NOT proven.
- D3. The receiver is pushed to **our own** folder `/data/local/tmp/shramko-n3`, not their `odji`, so a
  separately installed OpenN3Display is never touched. Same bytes, chmod, SHA-256 gate; only the path differs.
- D4. We bind WinUSB on MI_04 ourselves (`winpnp.bind_winusb`), and the control channel opens over that
  WinUSB driver (n3_adb.open_link WinUSB-first, libusb0 only as fallback). Never Zadig, never "run as
  administrator by hand". Their Zadig step is replaced, not kept.
- D5. The 181-models installed-Analog-Keep refusal is **kept** as a read-only pre-flight before the chain
  (owner safety-first: do not regress a protection), on top of the faithful chain like the firmware gate.
  v0.6.3's own check_analog (running-check) is also ported in n3_screen.
- D6. The report/check **diagnostics** (orchestrator/n3_report, device_profiles zv300) keep their factual
  "not officially supported by DJI" wording — a separate read-only diagnostic surface, pinned by test_n3_report
  / test_e3t_goggles3; goggles.the_n3_is_not_officially_supported already names the firmware. S5 changed only
  the window "being built / FAQ" texts the owner named.
- D7. The N3 "being built" item is exempt from lane 1.6.8's no-number rule so it can name firmware 01.00.0900
  (a version, not a date or a benchmark); every other item stays bare. Owner's instruction via coordinator.

## NEEDS NATIVE CHECK (S5 translations, 13 languages)
Keys changed: `faq.dji_goggles_3_goggles_2_and`, `shell.building_phone` (N3 line removed), `shell.building_n3_t`,
`shell.building_n3`. English is source; the following were translated by the agent and need a native pass:
cs, de, fr, hu, id, it, nl, pl, pt-BR, ru, tr, uk, zh-Hans. "DJI Goggles N3", "01.00.0900", "01.00.0400"
are left verbatim. ru/uk use "прошивка", de "Firmware", tr "yazılım sürümü", zh-Hans "固件".

## NOT proven (carried to the report — the hardware field step)
- On-wire developer-enable: the control-channel enable + root-adb bring-up is not run on an N3 here. The code
  is the shipped analog mechanism over self-bound WinUSB; the first N3 owner's run proves it (no-device rule 4).
- No live N3: no picture produced here. Proof is the twin (S2) + negative control, not a device run.
- D2/B-063: the no-composition-change bring-up is not re-run on our hardware. Upstream + our analog path use it.
- Latency: no native dxgi-nvenc sender ported; FFmpeg path only (v0.6.3 args verbatim).
- If the N3 enable needs rndis-tcp instead of the usb-adb default on hardware, it is one cfg flip
  (n3_transport.run_screen transport=) + the rndis-tcp twin transcript already exists.

## Step table (theirs = OpenN3Display v0.6.3; ours)
| step | theirs | ours | difference | reason |
|---|---|---|---|---|
| driver (MI_04) | Zadig -> WinUSB; else inbox | `winpnp.bind_winusb` MI_04; control channel opens over that WinUSB (open_link WinUSB-first, libusb0 fallback) | we bind, no Zadig, no admin | one-button law; D4 |
| entry: developer access | their N3 bring-up | proven analog bring-up (control channel + root adb over stock RNDIS), no composition change | none (no sys.usb.config) | D2 (B-063 cannot recur) |
| checks before start | `run_checks`: usb, adb, compat(device+fw), analog-off, encoder, network — stop at first fail | same keys, same order, same waits; + our firmware gate and Keep pre-flight before the first byte | our gates on top | no-device rule 1; coord pt 3; D5 |
| compat gate | device id + fw in manifest, before any byte | `n3_firmware` gate (0900/0400) before any byte, in check_compat over the session | gate data source | firmware check precedes first byte |
| transport | usb-adb or rndis-tcp | usb-adb default (video forwarded to 127.0.0.1, no address for the picture; control adb over the stock link, address DHCP'd on 0900 else one Windows "Yes"); rndis-tcp is the fallback | same default as theirs | D1 |
| receiver | push `n3_video0_rx` to `odji`, chmod 755, SHA-256; v0.6.3 build | push to `shramko-n3`, chmod 755, SHA-256; v0.6.3 build (e782bdf8) | folder name | D3 |
| stop stock UI / launch / LISTEN / sender / stop / screen back | v0.6.3 sequence | same sequence; FFmpeg args v0.6.3-verbatim; `[u32 LE len][Annex-B AU]`; DJI screen back on every exit | FFmpeg path only (no native sender) | no-device rule 1; coord pt 3 |

## Cost notes
- Most turns went to the hardware-enable question: the N3's control channel is the blackbox bulk channel
  (n3_adb), opened over libusb0 (Zadig). Finding that, and that the clean 0x64 enable is Goggles-3-only,
  took reading goggles_usb.enable/_open_windows + duml.enable_plan. Cheaper next time: this doc now states
  the N3 uses the blackbox channel and that the one-button fix is WinUSB-first in n3_adb.open_link.
- The adapter was first built reusing n3_adb (libusb0), which silently needed Zadig and contradicted the
  WinUSB bind. The fix (open_link WinUSB-first) is small; the lesson is to check the driver each primitive
  opens over before composing, not after.
- S5 was entangled with per-language pinning tests (test_gui_168/169) and a no-number rule that forbids the
  firmware version; reading those guards before editing (NUMBERS/WORDS/SOON/BANNED) is the cheap order.
- NO-SHIP fix: most turns went to the ORDERING bug — WinUSB was bound inside the chain (check_usb), but the
  Keep pre-flight opened MI_04 earlier, so a fresh machine hit the Zadig branch first. The fix moved the
  bind into the launcher's enable-before-pre-flight and made enable idempotent so the chain reuses it.
  Cheaper next time: a "who binds WinUSB, and is it before the first open?" assertion should exist from S1,
  not be discovered by the adversary; the guard scans say()/*Error() but NOT log(), so user-facing log()
  lines (admin/address) slipped it — the behavioural fresh-machine test (captures all output) is the real net.
