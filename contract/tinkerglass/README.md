# tinkerglass contract (pinned copies)

The two schemas the tinkerglass mode speaks (see [docs/TINKERGLASS.md](../../docs/TINKERGLASS.md)).
They belong to [tinkerglass](https://github.com/tinkerglass-org/tinkerglass) (AGPL-3.0-or-later, by
Zuim) and are copied here unchanged so the tests can check `eyepiece-pc/tg_wire.py` against the
official protoc code. Never edit them here: take a new copy from tinkerglass.

| File | Source in tinkerglass | Commit | SHA-256 |
|---|---|---|---|
| `eyepiece-rpc.proto` | `mods/pcdisplay/eyepiece-rpc.proto` (PC Display bridge protocol v4) | `2b09651429d3` | `e211c64ee4a3786b8a08341f170090a19df5d08c0f727464b35f5b27ec272dfa` |
| `tinkerglass-control.proto` | `contract/tinkerglass-control.proto` (control link, protocol 1) | `2b09651429d3` | `8daac7c0f1a23d5d88cc346e89330ef44d705e9af4b0898b4c2d42cd04971f2b` |

Both files are identical at tinkerglass `v0.1.1` (commit `eeb3281b5739`), the version run live. At `v0.4.0` (commit
`b461e9a6`) the bridge file is the same and the control file has one more request (`Power`), so this mode fits it.
tinkerglass' main (commit `225afd69`, 30.12.2026, not released) speaks control protocol 2 over other USB interfaces
(bcdDevice 0x0542): `eyepiece-pc/tg_usb.py` `NewerTinkerglass` names it, by the bcdDevice or by its Welcome.

`tests/test_tg_wire.py` compiles them with `grpcio-tools` when it is installed (`pip install grpcio-tools`)
and is skipped otherwise.
