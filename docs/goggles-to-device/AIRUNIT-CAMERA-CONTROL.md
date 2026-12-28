# Air unit camera control and telemetry over DUML

Source: the `metastreamer` project's `docs/protocol.md`, observed on DJI Goggles 2 with an
O3 Air Unit. Its camera commands come from YStreamer, its clock commands from the N3Live DUML
command dictionary, and its Goggles 3 notes from OpenSquirrel (MIT). This is a read-first
reference for talking to the air unit camera from Shramko Goggles Link; the synthetic
prototype lives in `tools/airunit-ctl/` and is checked by `tests/test_airunit_ctl.py`.

## Transport

The air unit camera is DUML address `0x01`; the goggles are `0x3C`. Camera settings are
command set `0x02`. ggl already frames DUML in `orchestrator/duml.py` (verified against the
real enable packet `550e04662a1b112740076401349d`); the prototype reuses that framing. All
multi-byte numbers are little-endian.

## Read-first rule

Reading a camera value is the set command **+ 1** with an **empty payload**; the answer starts
with a status byte (`00` = ok), then the value. A write is only ever sent with an explicit
flag — the prototype's `write_pkt` refuses (`PermissionError`) without `allow_write`. This is
the device-safety rule ggl already applies elsewhere: nothing is written to the air unit
unless the user asked for it by name.

## Camera settings (cmd_set `0x02`, to `0x01`)

| Setting | cmd_id | Write payload |
|---|---|---|
| Format | 24 | resolution code, frame rate code, `00` |
| Exposure mode | 30 | `01` auto, `04` manual; `00` |
| Shutter | 40 | `01`, u16 `32768 + speed` (1/speed s), `00`; speed 0 = auto |
| ISO | 42 | index into 25, 50, … 25600 (+1); `00` = auto |
| White balance | 44 | auto `00 00`; manual `06`, u16 kelvin/100, `ff ff` |
| EV | 46 | index into −3.0 … +3.0 in thirds, + 7 |
| Sharpness | 56 | −3 … 3 (signed byte) |
| Colour | 66 | `00` normal, `06` D-Cinelike, `3d` D-Log |
| Noise reduction | 68 | −2 … 1 (signed byte) |
| Anti-flicker | 70 | `00` auto, `01` 60 Hz, `02` 50 Hz, `03` off |

Resolution codes — 16:9 / 4:3: 1080p `10` / `98`; 2.7K `45` / `95`; 4K `16` / `103`.
Frame rate codes: 30→`3`, 48→`15`, 50→`5`, 60→`6`, 100→`10`, 120→`7`.

**Caveat (metastreamer):** resolution and frame rate do not "stick" on the O3 air unit yet.
Start with reading, and with exposure / ISO / shutter, before trusting a format write.

## Telemetry map

| cmd_set:cmd_id | Meaning |
|---|---|
| `06:1E` | goggles battery: payload byte 4 = % |
| `09:08` from `0x0E` | video link quality: byte 0 & `0x7F` = % |
| `00:81`, `00:82` | identity: product code in the first 32 bytes (`ZV900` Goggles 2, `WM1695` O3 Air Unit, …) |
| `02:80` | air unit recorder: byte 0 bit 7 = recording; u32 total MB at 5, free MB at 9, seconds left at 17; u16 recording time at 29 |
| `02:81` | camera state push: shutter u16 at 2, ISO index at 5, EV index at 6, resolution at 13, frame rate code at 14, exposure mode at 20, WB at 23–24 |

## Clock (goggles `0x3C`)

`00:4B` get date (answer: status, year u16, month, day, hour, minute, second); `00:4A` set
date (year u16, month, day, hour, minute, second). The goggles never set their own clock —
the DJI Fly app does, and the one in a goggles left alone can be months off.

## Goggles 3 notes (OpenSquirrel, MIT — not checked on Goggles 2)

- The LogicLink length is a **u32** (bytes 4..7), not a u16 followed by `00 00`.
- One registration packet (`17 00` …) sent once a second is enough for video; OpenSquirrel
  neither subscribes to `camcap_common` nor sends an app version.
- The goggles check the registered app once a second with five retries: they send the `19 00`
  heartbeat and each new `0x17` registration resets the counter. Goggles 3 answer the
  heartbeat with `1a 00 00 00` (4 bytes).
- The goggles serve one app at a time: DJI Fly on a phone and a bridge conflict.

## Status

Prototype only — `tools/airunit-ctl/airunit_ctl.py` plus `tests/test_airunit_ctl.py`, both
synthetic (no goggles, no air unit). The packet structure, the read-first rule and the
telemetry offsets are checked against the tables above. Live verification on a real O3 air
unit — and confirming which sender byte the air unit expects (metastreamer sends from `0x02`
as the app; ggl's DUML sends from `0x2A` HOST) — is a tester task.