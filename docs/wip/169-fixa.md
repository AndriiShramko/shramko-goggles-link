# Lane A `fixa` (train 1.6.9): three PC-side fixes, no goggles path

Base: `train-169`. Worktree `C:/dev/ggl-wt/169-fixa`, branch `wip/169-fixa`. Task: `C:/dev/ggl-wt/workflows/prompts/t169-lanes.md` Lane A.

## Status

- [x] C4 report model: `orchestrator/feedback.py` `_ANSWER` reads 1.6.7+'s `identity before the encoder test: "..."`;
      a refusal's `DJI Goggles X found on USB` names the model when there is no answer and no bridge start line.
      Test `tests/test_gui_u161_s2_fix1.py::test_c4_the_report_names_the_goggles_the_run_found` (exact report lines,
      serial lines left out). NEG OK. Feedback/report tests: 204 passed.
- [x] C2 AMD names miss AMF: `eyepiece-pc/eyepiece_pc.py` `adapter_vendors`/`encoder_possible` decide by PCI vendor
      id when known (`gpu_probe.VENDORS`), else by the old vendor substring plus brand words; `orchestrator/winpnp.py`
      `pci_vendor_id`, `display_adapters(with_ids=True)` (default call unchanged). Tests `tests/test_probe_stats.py`
      `test_c2_*`; NEG OK; adapter/encoder/winpnp tests 949 passed, 3 skipped. On this PC (RTX 4090) the real call
      gave vendor_id 0x10DE; no AMD card here, so the AMD path is checked by tests only.
- [ ] C1 exclusive fullscreen restart: `_stream_one` 0.2 s after the ddagrab "Generic error in an external library"
      with >= 30 shown frames, hint once per run.
- [ ] ruff on changed files, `scripts/scan_injection.py --diff train-169...HEAD`.

## Cost notes
