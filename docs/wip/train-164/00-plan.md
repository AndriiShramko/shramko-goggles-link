# Train 1.6.4: laptop picture quality, CI flakes, clearer start errors

Base: `origin/main` 4267a0d (1.6.3). Branch `train-164`. Lead 32 (06.12). Device-safety rules, gates, release order:
`docs/wip/train-plan/00-common.md`. Lead's folder: `C:/dev/ggl-wt/review-32/` (`decisions.md`).

## Inputs
- Owner 06.12 ~01:10 (train-163 plan): on a hybrid laptop Goggles 3 show compression problems every second, DeoVR lags
  on Goggles 3 (Integra clean). Diagnosis `C:/dev/ggl-wt/review-30/laptop-g3-diag.md`; the laptop's A/B (vault task
  "задание ноутбуку, Goggles 3 качество и DeoVR (06.12)") picks the direction of `u163-q`.
- Reports 06.12: A-20261206-0002/0003 (1.6.2, stock Goggles 3, "adb not found; set SHRAMKO_ADB or install
  platform-tools" on a PC where the installer put adb.exe next to the program); A-20261206-0006 (1.6.3, hybrid laptop
  Intel + RTX 4060: autotune step-down loop, then "goggles stopped answering") = the `u163-q` class.
- CI 06.12: `tests/test_web360_selftest.py::test_pass_deovr_like_page_direct_hook` failed once on hosted Windows
  (adapter 'deovr-gyro (fallback)' instead of 'deovr-direct'); P0 selftest "driver off" 0.0503 deg against 0.05.

## Lanes
| Lane | What | Owns files | Checks |
|---|---|---|---|
| `u164-fix` | F1 web360 selftest flakes; F2 the adb lookup says why the bundled adb.exe did not start | `scripts/web360_selftest.py`, `tests/test_web360_selftest.py` (and only test fixtures/pages they load); `orchestrator/deploy_goggles3.py` `find_adb` and its message only, GUI text for that error if the GUI maps it (i18n en/ru/uk/pl/tr), new tests | review, one agent, with a goggles-safety section (F2 is in the deploy module: nothing sent to the goggles may change) |
| `u163-q` | after the laptop A/B (Intel QSV IDR every 1 s through a ~2-frame CBR buffer; DeoVR page on the Intel GPU) | tbd | review + goggles adversary if it touches the receiver path; G8 on Goggles 3 |

## Live checks owed before release (G8)
- Late-dropped during the head-tracking browser sessions: 1.6.3 G8 showed 54 (simulator) and 21 (DeoVR) while the
  browser renders on the same GPU. Compare with 1.6.2 on the same PC, same pages, one goggles power session.
- The full G8 list of `00-common.md`, including the path from power-on.
