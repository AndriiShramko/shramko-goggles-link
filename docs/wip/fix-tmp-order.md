# Lane fix-tmp-order: watchdog push refused in /data/local/tmp (hotfix on v1.5.0)

Base `eb5c37f` (= v1.5.0). Diagnosis: `C:/dev/ggl-wt/review-24/bugs/diag-1600.md` sections 0-3.
Issues: #131 #136 #85 #76 #128 #71 #79 #87 #122. Fake adb only; no device, no launcher run.

## Status
- [x] E: D12 (`file_contexts` lines naming /data/local/tmp, filtered on the PC before the line cap) and D13
      (`selinux_candidates` count) in the H8 read set (`tmp_refusal_report`; `scan_report` passes its count)
- [x] A: read-only probe `TMP_PROBE` (`ls -ld /data/local/tmp 2>&1`) in `take_guard` after the earlier watchdog
      is ended; refused = `permissive_first` (SELinux write, then watchdog push + start), else 1.5.0 order
- [x] A2: watchdog `act()` with `WD_CLOSED` writes pid/stop/alive removal and its final state before
      `restore_selinux`; PC `_closed_stop` / `_closed_watchdog_stop` (devmem read decisive)
- [x] A3: closed order + unknown firmware with != 1 match: refusal before any write, no unwind
- [x] Uninstall: same order; watchdog with `WD_CLOSED=uninstall` removes its own files before SELinux
- [x] chmod: mode recorded by the probe; `WD_TMPMODE` to the watchdog + `tmp_mode_back` on the PC; unknown mode = no chmod
- [ ] new tests `tests/test_fix_tmp_order.py` + harness tests; NEG control on eb5c37f
- [ ] affected test files + gates G1-G6

## Not verified
- Everything here is fake-adb / harness only. No refusing unit was available (and none is allowed).

## Cost notes
