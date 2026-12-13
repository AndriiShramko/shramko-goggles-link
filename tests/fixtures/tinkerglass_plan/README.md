Golden output of upstream tinkerglass' own planner (`makePlan`, commit f5042f0) for the pinned bundle, selection `mods=[analog]`,
boot start on. Stub values (the planner needs no device): firmware `01.00.1600`, platform `zv902`.
Regenerate: from `C:/dev/_wt/tg-build` run `node node_modules/tsx/dist/cli.mjs <repo>/tests/fixtures/tinkerglass_plan/make_golden.mts <bundle.zip> <this dir>`.
`orchestrator/analog_menu.plan()` must equal these files byte for byte (`tests/test_analog_menu.py::test_plan_equals_upstream_golden`).
