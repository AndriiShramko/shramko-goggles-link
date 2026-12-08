# u166-community (1.6.6)

## Status
- [x] 1 builder: SEP regex (` - `, ` – `, ` — `) in tools/community/build_feed.py; tests from real lines, negative control NEG OK
- [x] 2 CONTRIBUTORS.md 1.6.5 and 1.6.4 person lines with em dash; snapshot regenerated (37 people, Zeyphers added)
- [x] 3 door "Contributors ranking on GitHub" (LINKS['contributors'] = .../graphs/contributors) at the honor board; keys in en.json only (other languages show English via fallback); shell.html inline table synced
- [x] 4 gate: tests/test_gui_community.py::test_snapshot_lists_exactly_the_people_of_contributors_md (runs in G4, ignores dates so a shallow clone is fine); tools/community/publish_feed.sh (builds, validates, prints git commands, no push)
- [x] 5 tests community + i18n + ui_rules 111 passed; ruff clean on gui, tools, test file

## Cost notes
- Most turns: finding where the door/i18n/inline table must be touched (shell.html inline en table needs scripts/sync_shell_i18n.py); a pointer in agent-map would save 2 turns.
