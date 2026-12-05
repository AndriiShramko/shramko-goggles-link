# Goggles simulator (test tool, never deployed)

The simulator runs the real `eyepiece_bridge` sources on a PC (x86-64 Linux or WSL2). A fake DJI HAL with the goggles' measured decoder and display timing stands in for the hardware. It lets you check receiver-side queueing and the low-latency patches (`../patches/natartos-f51ba1d/`) without goggles. **Numbers from it are simulated, not measured.** The HAL timing comes from earlier measurements on Goggles 3 (`docs/wip/t2-s-live.md`), and everything else is modelled.

| File | What it is |
|---|---|
| `fake_hal.c` | A stand-in for `libduml_hal` / `libduml_vcodec`, reached through `-Ddlopen=fake_dlopen`. See the decoder and display timing below. |
| `sim_bridge.c` | Includes the unmodified `eyepiece_bridge.c`. With `SIM_POSE=1`, it adds a synthetic 100 Hz head-pose sweep for the head-tracked paths. |
| `build_sim.sh` | Builds `eyepiece_bridge_sim` as a static x86-64 binary with the NDK's x86-64 clang. |
| `sim_client.py` | Speaks the Eyepiece protocol like the sender. It sends small synthetic access units at a fixed rate, without an encoder, and reports receive -> latch, credits and skips on the receiver's own clock. |
| `window_check.py` | Joins the latch trace with `sim_client.py --dump`. It measures how far the `-X` window is from the head pose at mid-panel, against the unsteered centre. |
| `sanitize/` | Sanitizer and fuzz checks of the bridge: AddressSanitizer + LeakSanitizer + UBSan, ThreadSanitizer and valgrind builds against these scenarios and 28 malformed messages. For every receiver change; see [sanitize/README.md](sanitize/README.md). |

Decoder and display timing in `fake_hal.c`:
- **Decoder:** one stream at a time, `SIM_DECODE_US` per picture (default 2900).
- **Display:** a FIFO of 6 that refuses a push when full. It latches every `SIM_REFRESH_US` (default 10000) and gives the previous frame back `SIM_POP_DELAY_US` after the latch (default 200).
- **Descriptor check:** every pushed frame descriptor is checked like a careful driver would: NV12, stride, both planes inside the buffer, and the luma start aligned to `SIM_X_ALIGN` bytes. A bad descriptor is refused; `SIM_STRICT=1` aborts.

## Run

```sh
# build: an unpatched natartos tree at f51ba1d, or one with the patches applied
# (git -C <tree> am <repo>/goggles-mods/patches/natartos-f51ba1d/*.patch)
SRC=<natartos tree> NDKBIN=<NDK llvm bin> bash goggles-mods/sim/build_sim.sh /tmp/sim

# Linux / WSL2
/tmp/sim/eyepiece_bridge_sim -W 2000 -l /tmp/sim.log &
python3 goggles-mods/sim/sim_client.py --fps 100.3 --seconds 20
python3 goggles-mods/sim/sim_client.py --fps 240 --ref-every 2 --pacing 3 --seconds 20

# -X window steering (stop the first bridge before)
SIM_POSE=1 SIM_TRACE=/tmp/trace.txt /tmp/sim/eyepiece_bridge_sim -W 2000 -X 16 -l /tmp/sim.log &
python3 goggles-mods/sim/sim_client.py --stream 2304x1296 --view-ppd 44 --dump /tmp/run.json
python3 goggles-mods/sim/window_check.py /tmp/trace.txt /tmp/run.json
```

The access units from `sim_client.py` are not decodable pictures. Do not point it at real goggles unless the bridge runs with the null decoder (`-N`).

## Simulated results

All runs used the fake HAL defaults: 10 ms refresh, 2.9 ms decode.

| Case | Receive -> latch, mean |
|---|---|
| PC at 100.3 fps, stock display FIFO | 39.6 ms |
| PC at 100.3 fps, `-W 2000` | 9.6 ms |
| `-W 2000`, pacing, one reference in 2 or 4, PC at 240 fps | 8.1 ms, no queue growth |
| Same, PC at 360 fps | 8.7 ms (718 superseded pictures skipped) |

`-X` steering, 100 Hz pose sweep at 44 px/deg. The value is the head pose error at mid-panel, rms:

| Case | Steered | Unsteered |
|---|---|---|
| 100 fps | 0.05 deg | 0.49 deg |
| 100 fps, view tag 80 ms old | 0.22 deg | 2.29 deg |
| 30 fps, with `-Y` | 0.03 deg | - |
| 30 fps, without `-Y` | 0.35 deg | 0.81 deg |

The commit messages in `../patches/natartos-f51ba1d/` carry the same numbers. They show what the receiver logic does with the modelled timing. They are not a statement about real goggles: the display's real FIFO behaviour, the descriptor fields `-X` uses, and the MCU timing still need a check on goggles.
