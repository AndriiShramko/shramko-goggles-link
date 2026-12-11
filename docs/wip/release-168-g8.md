# Release 1.6.8: G8 live check (lead 38, 11.12.2026)

## Candidate
- Installer: `ShramkoGogglesLink-Setup-1.6.8.exe`, 64,302,194 bytes,
  SHA-256 `e626dfc34b201c2f2a1e6c541932721c6ea1f68e726e9b1f2b7e46d4ea1c7908`.
- Built from `release-168` at `1762891` (`p168_build.sh`): build rc 0, `--selfcheck` in a fresh APPDATA PASS (3 PASS, 0 FAIL).
- Commits after the candidate change docs only (merge of #272, notes, STATUS, this report).

## Bench
- Main PC (RTX 4090), DJI Goggles 3 alone on USB: `Goggles 3 (zv902)`, Port_#0004.Hub_#0002 (`dji_usb.ps1`).
- Lock `C:/dev/.goggles-lock` held for the series by the driver `C:/dev/ggl-wt/lead-tools/g3_run37.py`.
- No GoPro on the bus: the picture is judged by the goggles' own counter of frames shown on their display.

## Runs (`--cli --no-update-check`, 90 s each, end only by Ctrl+C in the program's own console)
| Run | READY | Goggles' counter | End | Goggles after |
|---|---|---|---|---|
| 1 | after 37 s: "the goggles are showing your screen" | shown 259 at the last stats line | rc 0 after 136 s | `/vendor` ro; ours: none; `getenforce` Permission denied (non-root shell, same as the 1.6.7 G8 sim run) |
| 2 | after 35 s | shown 5365 | rc 0 after 134 s | **Enforcing**; `/vendor` ro; ours: none |

`watchdog.state: acting` after both runs, the same line as in the 1.6.7 G8 evidence (`r167/g3-3288677-*`).
Before the series adb did not see the goggles (they are not in ADB mode before the program starts), as in 1.6.7.

Evidence: `U:/Temp/goggles-video/r168/g8-1762891/` (`journal.txt`, `run1.txt`, `run2.txt`, `state-*.txt`).

## Verdict
**G8 PASS (short).** 1.6.8 changes texts, the window's Build it with us panel and the analog panel, translations and
docs; the code that talks to the goggles is unchanged since 1.6.7.

## Not covered (named in the release notes and docs/STATUS.md)
- Path from zero (goggles switched off and on), the simulator scenario, the window acceptance (A-UX) of every tab.
- A run with only an Integra on USB (the Integra code is the same as in 1.6.7).
- The new panel buttons opening their pages from the real window (covered by headless Edge with a stand-in API).

## Gates on the candidate
- G1, G2, G5, G6, LINKS PASS. G3 and three `test_deploy_guard.py::test_launcher_*` tests in G4 failed with code 3
  because the full gate run overlapped this live run (the second-copy guard saw the running program); re-run alone
  after the live run: G3 PASS ("window_closed: PC side ok, goggles side ok"), the three tests 3 passed.
  Full G4 otherwise: 4989 passed, 47 skipped.
