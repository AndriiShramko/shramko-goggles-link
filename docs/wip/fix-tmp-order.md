# Lane fix-tmp-order: watchdog push refused in /data/local/tmp (hotfix on v1.5.0)

Base `eb5c37f` (= v1.5.0). Diagnosis: `C:/dev/ggl-wt/review-24/bugs/diag-1600.md` sections 0-3.
Issues: #131 #136 #85 #76 #128 #71 #79 #87 #122. Fake adb and the shell harness only; no device, no launcher run.

## Status
- [x] E: D12 (`file_contexts` lines naming /data/local/tmp, filtered on the PC before the line cap) and D13
      (`selinux_candidates` count) in the H8 read set (`tmp_refusal_report`; `scan_report` passes its count) - a553cbf
- [x] A: read-only probe `TMP_PROBE` = `ls -ld /data/local/tmp 2>&1` (`tmp_probe`); refused = `permissive_first`
      (SELinux write, then watchdog push + start), else the 1.5.0 order - a553cbf
- [x] A2: watchdog `act()` with `WD_CLOSED` removes pid/stop/alive and writes its final state before
      `restore_selinux`; PC `_closed_stop` + `_closed_watchdog_stop` (devmem read decisive) - a553cbf
- [x] A3: closed order + firmware not in KNOWN_BUILDS + != 1 match: refusal before any write, no unwind - a553cbf
- [x] Uninstall: same order; watchdog with `WD_CLOSED=uninstall` removes its own files before SELinux - a553cbf
- [x] chmod: mode recorded by the probe; `WD_TMPMODE` to the watchdog + `tmp_mode_back` on the PC; unknown mode = no chmod - a553cbf
- [x] tests `tests/test_fix_tmp_order.py` (26), golden `tests/data/fix_tmp_order_1_5_0.json`, harness snapshot - bce47d4
- [x] H8 tests know D12/D13 (`test_h8_tmp_refused*.py`: read count 20, D13 reads whitelisted by exact text);
      D13 reads capped at `H8_TIMEOUT_S` (`selinux_candidates(timeout=)`; normal path unchanged) - 21b123f
- [x] NEG control (neg_control.py, ref eb5c37f, files deploy_goggles3.py + natartos_watchdog.sh + SHA256SUMS.txt):
      `NEG OK`, junit: tests=26 failures=26 errors=0 skipped=0
- [x] affected test files (42 files that import deploy_goggles3 / the harness): 758 passed, 15 failed, 4 skipped
      before the H8 test update; the 15 were the H8 exact-list tests (D12/D13), fixed in 21b123f; then
      h8 + h8_adv + fix_tmp_order + deploy_guard: 152 passed, 3 failed = the 3 launcher tests of
      test_deploy_guard.py, which return SECOND_COPY_RC because another lane's live `shramko_goggles_link.py
      --experimental-bridge` holds the machine-wide instance guard; the same 3 fail on eb5c37f now (neg_control
      run: "3 failed"), so not this change. Not re-run with the guard free.
- [x] gates run once (`scripts/gates.py --base origin/main`, at 21b123f): see "Gates" below

## Gates (2026-12-04, machine shared with other lanes: a live `--experimental-bridge` launcher and 2 full suites)
- G1 PASS, G2 PASS, G5 PASS (ruff: all checks passed), G6 PASS (0 hard, 0 notice), LINKS PASS.
- G3 FAIL rc=3 = SECOND_COPY_RC: "already running in another window" (the other lane's live launcher holds the
  global one-copy mutex). Not re-run with the guard free (no way to free it without touching their run).
- G4 hit the gate's 900 s limit at 90% (last test `test_web360_fix20a.py::test_m1_stop_during_launch_leaves_no_browser`):
  1904 passed, 19 skipped, 7 failed (`logs/gates/G4.log`). The 7: the 3 launcher tests of test_deploy_guard.py,
  2 of test_start_notice.py and 1 of test_stock_restore.py (all SECOND_COPY_RC; with the guard under a private
  mutex name, scratch plugin, all 6 pass), and `test_vr360_decode.py::test_decoder_thread_follows_the_clock`
  (fails on eb5c37f too under the same load). The last 10% of G4 did not run: **not verified**; lead: G4 and
  G3 again when the machine is free.

## Design as built (for the adversary)
- **Probe place.** Inside `take_guard`, after `stop_by_watchdog` + `stop_watchdog`, before the first write. Not
  before `take_guard` as the brief said: an earlier watchdog still watching keeps the goggles permissive, so a
  probe before its stop would pass, its stop then sets enforcing back and the push is refused (TmpRefused). After
  it, the probe sees the state this session writes into. Before the probe, as in 1.5.0: reads + `WD_STOP`.
- **Probe rule.** Closed = ls answers `/data/local/tmp: Permission denied` and gives no listing. No answer, an
  exception, any other text = doubt = the 1.5.0 order (a doubtful probe never moves the SELinux write earlier).
- **Open folder (our bench, the 1.5.0 live series).** The command list of deploy + stop and of uninstall is the
  1.5.0 list plus the one probe line: recorded on eb5c37f with the same fake (`gen_golden`, scratch) into
  `tests/data/fix_tmp_order_1_5_0.json`; the new code minus the probe is byte-for-byte equal (cmp: same) and a
  test pins it. The watchdog start command has no extra words there (`_wd_env` empty for mode 777).
- **Closed folder, deploy.** take_guard returns `'selinux_first'` → `[1/6]` → `selinux_permissive` (rule 4 as
  always: table or exactly one structural match, 4-byte pre-read, one byte, read-back) → rule-B read of the
  state file → probe again for the mode → `push_verified` (rule 6: .tmp, sha256sum, mv) → `start_watchdog`
  with `WD_CLOSED=deploy [WD_TMPMODE=nnn]` → `watchdog_cgroup` and the rest exactly as today.
- **A3.** With the closed order a firmware without a KNOWN_BUILDS entry and 0 or 2+ matches refuses with zero
  devmem writes, no push, no remount, no watchdog start, and deploy/uninstall do not run the unwind (nothing
  to undo); the only non-read sent is `WD_STOP` before the probe, as 1.5.0 sends it there. One match: goes on.
- **A2, watchdog.** Only with `WD_CLOSED` (from the start command, never a file, so nothing stale): after
  stock UI, vendor ro and the mode, it removes stop/pid/alive and writes `done` (or `blocked`), then
  `restore_selinux`; a read-back mismatch leaves permissive, so its `blocked` write still lands (rule B).
  Without `WD_CLOSED` the 1.5.0 order stays: on open goggles the PC's `WD_STOP` kills at once on `done`, so a
  `done` before the devmem write would race the kill.
- **A2, PC.** `stop_receiver` on a closed session runs `_closed_stop`: if the devmem word still reads
  permissive the PC can see, so it does its own pkill / bridge check / `restore_stock_ui` / mode back first
  (the watchdog still guards meanwhile), then the stop request; the decisive check is `_devmem_read` reading
  enforcing (`_closed_watchdog_stop`), only then `WD_STOP`; `restore_enforcing` reads as always. No write by
  the PC to SELinux anywhere (rule A kept).
- **Uninstall, closed.** Same order; `WD_CLOSED=uninstall` makes the watchdog remove its log, state and its
  pushed script before its SELinux step (`LOG=/dev/null` after). The PC skips its own rm of the watchdog files
  (it would be refused) and says the folder is not checked; `/vendor/natartos` is checked by `ls -d` as today.
- **chmod 777.** The probe gives the mode. 777 (our bench) = nothing new. Another known mode = `chmod 777` as
  before, `SESSION['tmp_mode_owed']`, the watchdog gets `WD_TMPMODE` and sets it back in `act()` (before
  SELinux), the PC sets it back again and reads it (`tmp_mode_back`) at the stop. Unknown mode = the
  `chmod 777` part is not sent at all (a mode that cannot be set back is not changed). No new file, no new place.

## Pre-guard window (closed-folder goggles only; reverses train-1 t1d #2 there)
From the one SELinux byte write (`busybox devmem <addr+1> 8 0x00`; the session marks it owed just before) to
the `setsid sh .../natartos_watchdog.sh` of `start_watchdog`. In it: the permissive poll (live 1.2.0 on these
units: "permissive after 0.1 s"; bound 30 s), `cat` of the state file, `ls -ld`, `sha256sum`, one `adb push` of
the watchdog (about 20 KB) to `.tmp`, `sha256sum`, `mv -f`, the restore file `echo`. Estimate (not measured):
about 1-2 s. Nothing else happens there: no remount, /vendor stays ro, no inject, no receiver.
- Cable pulled / PC dies / adb dies in it: SELinux stays permissive, service mode and root adb stay on (they do
  in every version until power-off). At most an inert `natartos_watchdog.sh(.tmp)` in /data/local/tmp. Nothing
  persists: the SELinux state is a kernel RAM word, enforcing again at the next boot; service mode ends at
  power-off.
- The PC stays but a step fails (push mismatch, refused even under permissive, Ctrl+C): the unwind
  (`_closed_stop`, `wd_pending`) sends no stop request (no watchdog of this session), checks the UI, reads the
  devmem word, and prints RECOVERY (power-off) to the console. The PC never writes enforcing (rule A).
- Why no worse than 1.2.0: 1.2.0 made the same write first on the same units and had no watchdog at all, so a
  PC death at any point of a 1.2.0 session left permissive AND the injected receiver until power-off. Here the
  unguarded span is the 1-2 s before the watchdog runs, with nothing of ours started yet; after it the
  watchdog guards as in 1.5.0.

## Residual (known, not solved here)
1. Closed unit, the watchdog stopped by itself first (Back with `--goggles-buttons`, receiver crash): the PC's
   later stop hook finds enforcing back, cannot read the watchdog log, and says BLIND_UNKNOWN (not RECOVERY).
2. stream_rounds: if a round's stop failed to set the mode back (watchdog killed and PC fallback refused), the
   next round reads 777 and the original mode is lost.
3. `_closed_stop` lets the PC stop the bridge and restore the UI while the watchdog is still watching (two
   actors for a moment; the watchdog's own act then finds stock already).
4. TmpRefused stays for the case the probe passed (or was doubtful) and the push is still refused.
5. Docs not rewritten (SECURITY.md, docs/warnings.md, FAQ, ARCHITECTURE: "watchdog before the SELinux step");
   for the lead with the release notes.

## Not verified
- Everything is fake-adb / shell-harness only. No refusing unit exists here; the G1 label guess is unproven.
- That `busybox devmem` reads work for `u:r:su:s0` under enforcing on refusing units (the PC's decisive check).
- That `chmod` of /data/local/tmp by the watchdog works on a stock-labelled folder while permissive.
- The window length (estimate, not measured).
- D13 on a real refusing unit: the 32 MB `dd` of /dev/mem is capped at 10 s (`H8_TIMEOUT_S`); a slow link logs
  "read failed" instead of the count.

## Cost notes
- 2026-12-04 lane worker: about 55 replies (over the 30 budget). Most went to waiting on gates on a loaded
  shared machine (G4 15 min, 6 wait turns) and to the instance-guard failures that looked like regressions.
  Cheaper: run G4 only when no other lane runs a launcher or a suite (check `Get-CimInstance Win32_Process`
  first), and a gates option that takes the one-copy guard under a private name for tests.
- 2026-12-04 adversary (review-24/fix-tmp-order-adversary.md, HOLD, tests 4ff3cb7): about 20 replies; most went to
  reading the stop path end to end (watchdog act, WD_STOP, _closed_stop, deadman). Cheaper: a one-page state table
  "who writes which state file when, under which SELinux mode" next to the design, since F1 hides in that ordering.
