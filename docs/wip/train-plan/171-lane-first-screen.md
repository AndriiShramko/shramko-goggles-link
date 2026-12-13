```
RESUME-FIRST: before anything run `git log <BASE>..HEAD --oneline`, `git status --short` and read
"## Status" in docs/wip/<LANE>.md. If work exists, you are continuing it: never redo committed steps or
re-run checks that passed for unchanged inputs; uncommitted files are your predecessor's work in progress —
inspect the diff, finish or revert it, commit first. CHECKPOINTS: commit after every finished step and
update the Status checklist in the same commit; commit before any run longer than 2 minutes.
```

```
COST: every reply re-reads your whole context. Start from the lane status file and docs/agent-map.md.
Read a file by the needed slice, once; keep
command output under 3k tokens (tail, counts, logs to a file). Write files with the Write tool, never a
heredoc. Negative control in one command: neg_control.py --repo R --ref OLD --files F -- <test>.
Before returning add one line to "## Cost notes": what took the most turns, what would make it cheaper.
```

# Train 1.7.1, lane `first-screen`: the first screen names every supported model

Goal, the owner's words (13.12.2026, translated): "Why, when I open the program, does it tell me to connect the
Goggles 3, if it already works with many other goggles?"

Spec: `docs/wip/train-plan/171-analog-panel.md`, part B (what is wrong, where, the table of lines per USB state).
Base: `<BASE>` (written by the lead in Status 0). Branch `lane/171-first-screen`. This lane merges before the analog
lane: both edit `gui/ui/i18n/en.json`.

## Files this lane owns

- `orchestrator/device_profiles.py`: a new `support` field per Profile (`'supported'` | `'experimental'` | `'no'`) and
  `supported_sentence(lang_template)` built from PROFILES. Integra `support='supported'`, Goggles 2 `'experimental'`,
  N3 `'no'`, Goggles 3 `'supported'`. The existing `supported` flag and `dispatch` keep their behaviour: before
  touching `supported=False` of zv901, find every reader of it (`grep -rn "\.supported\b"`) and write in Status what it
  gates. If it gates a code path, leave it and add `support` beside it; no behaviour change in this lane.
- `gui/home.py` (`NOGOGGLES_TEXT`, the N3 line), `gui/ui/screens/home.html` (the plug line), the console
  `SUPPORTED_TEXT` use in `shramko_goggles_link.py` (2 lines only).
- Keys `py.home.nogoggles`, `home.plug_the_dji_goggles_3_into`, `faq.dji_goggles_3_goggles_2_and` and the N3 key in all 8
  files `gui/ui/i18n/*.json`: a template with `{supported}` and `{experimental}`; model names are not translated. The
  other 7 languages: translate the new template by the meaning of the English line; keep each file's style.
- Tests: new `tests/test_first_screen_models.py`.

Not this lane: head-tracking, `video360.*`, `picture.*_g3` and analog texts (they are right: those features are
Goggles 3 only); the analog panel.

## Stages

1. **Code and English** (by spec). `support`, `supported_sentence()`, home texts, console text. Done: the tests below pass.
2. **Locales** (by spec). The 3 keys plus the N3 key in 8 files. Done: the i18n guard tests pass; no file has a
   first-screen key with "Goggles 3" alone.
3. **Review** (one independent agent, `code-review` on the lane diff). `SHIP`/`HOLD` first line. No goggles-safety
   adversary needed unless the diff touches `dispatch`, USB, adb or service mode (then it does).

## Tests without goggles

- The sentence is built from PROFILES: add a fake profile in the test, the sentence names it; remove Integra's
  `support`, the test fails.
- A first-screen key in any of the 8 files that names only "Goggles 3" fails the test (NEG: the 1.7.0 files fail it).
- Home with nothing on USB shows the new line; with a fake N3 on USB shows "found, not supported yet, nothing was sent"
  and no Start; with a fake Integra shows "DJI Goggles Integra connected." as today.
- `dispatch` results for zv902, zv901, zv900, zv300 are unchanged (table test against the base).
- NEG control of the new test file against `<BASE>`: `neg_control.py` prints `NEG OK`.

## Live check

None needed on goggles (texts only). The lead looks at the first screen of the built exe with nothing on USB and with
the Integra on USB, screenshot each, in the G8 report of the train.

## Status

- [ ] 0. Lead: `<BASE>` sha written here
- [ ] 1. Code and English, tests
- [ ] 2. Eight locales, i18n guard tests
- [ ] 3. Review `SHIP`

## Cost notes
