# Known faults: what the person sees, and where it is in the code

For an AI agent that repairs [its person's own copy](your-own-copy.md) or answers a question. Find the row by what the
person sees. If their version is older than "Repaired in", the newest version is the repair. Every row comes from this
repository; the last column says from where. Line numbers drift: search for the name.

| What the person sees | Cause | Place in the code | How to check | Repaired in | Source |
|---|---|---|---|---|---|
| Every Start answers "Another program is working on the goggles", and nothing else runs | A run that crashed left its marker in the PC's temporary folder without the line that says whose it is | `orchestrator/tg_coexist.py` `AnalogLock` | `tests/test_b124_stale_lock.py` | 1.9.1 | [1.9.1](releases/1.9.1.md) |
| Goggles 3: a good picture, then the connection ends after 17 to 29 seconds, again and again | wtfosG3 / ThirdParty still runs in the goggles' memory | `orchestrator/foreign_mods.py` `scan`; log line `mods:` | `tests/test_190_foreign_mods.py` | 1.10.2 (says to switch the goggles off and on) | [1.10.2](releases/1.10.2.md) |
| GTX 1650: "Multiple reference frames are not supported by the device", the processor encodes | The card refuses `-refs 1` | `eyepiece-pc/eyepiece_pc.py` `NVENC_REFS_ERROR` | `tests/test_nvenc_refs0.py` | 1.7.0: try it on yours and tell us | [1.7.0](releases/1.7.0.md), issue #300 |
| The NVIDIA card does not encode, the program says that its driver is too old | FFmpeg 9.1 needs NVIDIA driver 610 or newer; a GTX 900 or 10 has none | `eyepiece-pc/autotune.py` `NVENC_NEEDS_DRIVER`; Integra and Goggles 2: `orchestrator/bridge_goggles2.py` `x264_candidates` | `tests/test_bridge_186_x264.py` | 1.6.7 says it; the processor takes over on Goggles 3, and since 1.8.6 on Integra and Goggles 2 | [1.6.7](releases/1.6.7.md), [1.8.6](releases/1.8.6.md) |
| Older AMD card (Radeon RX 580): "Encoder initialization failed with error 3" | The card refuses the word `ultralowlatency` | `eyepiece-pc/eyepiece_pc.py` `AMF_USAGES` | `tests/test_187_amf_older_cards.py` | 1.8.7: try it on yours and tell us | [1.8.7](releases/1.8.7.md) |
| 100 pictures a second fall to 50 when a game draws fewer | The program took a slow game for a slow PC | `eyepiece-pc/autotune.py` `StepPolicy`, `STEP_FLOOR_FPS` | `tests/test_step_policy.py` | 1.6.7 | [1.6.7](releases/1.6.7.md) |
| Strong PC, 100 asked, only about 65 pictures a second, uneven | Windows' screen grabber waits on a 15.6 ms clock | `eyepiece-pc/capture_pace.py` `Pacer`; log line `Even capture:`; `SHRAMKO_CAPTURE_PACE=0` is the old way | `tests/test_187_capture_pace.py` | 1.8.7 | [1.8.7](releases/1.8.7.md) |
| Goggles 3: the picture stands still for 0.2 to 0.9 s | The sending queue took pictures that came together for a backlog; the log says `picture frozen` with the cause `queue` | `eyepiece-pc/eyepiece_pc.py` `FreshQueue` | `tests/test_186_queue_freeze.py` | 1.8.6 up to 75 pictures a second; **open above 75** | [1.8.6](releases/1.8.6.md), [STATUS](STATUS.md) |
| Goggles 3: the picture stops or drops in the first seconds | The goggles' queue is full before their decoder is open | `eyepiece-pc/eyepiece_pc.py` `keyframe_force_expr` | `tests/test_182_startstall.py` | 1.8.2 | [1.8.2](releases/1.8.2.md) |
| The window stays at "Stopping" without a Stop button, the picture is back | After a reconnect the window took the stop of the lost connection for its own | `gui/stream.py` `_lost_path_stop` | `tests/test_183_stopfix.py` | 1.8.3 | [1.8.3](releases/1.8.3.md) |
| A game in exclusive fullscreen: the picture restarts | The game changes the screen mode and Windows ends the capture | `eyepiece-pc/eyepiece_pc.py` `MODE_CHANGE_HINT` | `tests/test_fullscreen_mode_restart.py` | 1.6.9 restarts faster and says it: set the game to borderless fullscreen | [1.6.9](releases/1.6.9.md), issues #76, #77 |
| "Windows sees the goggles, but adb on this PC does not reach them" | Another program (phone mirroring, remote control) runs its own adb of another version | `shramko_goggles_link.py` `ADB_NOT_SEEN_TEXT`, `own_adb_path` | `tests/test_b081_foreign_adb.py` | 1.8.4 names it; the person closes that program | [1.8.4](releases/1.8.4.md) |
| Windows shows the goggles on USB "but has not set up a driver for them yet" | The first driver setup on a PC takes minutes | `shramko_goggles_link.py` `reach_service_mode`, `NO_DRIVER_WAIT_TEXT` | `tests/test_b075_no_driver_wait.py`, `scripts/simulate_waiting.py nodriver` | 1.8.4 waits and goes on by itself | [1.8.4](releases/1.8.4.md) |
| "Unexpected problem" right after the goggles were switched on | The goggles are on USB but still starting | `orchestrator/goggles_usb.py` `NoHandshake` | `tests/test_b084_no_handshake.py` | 1.8.5 waits and tries 3 times | [1.8.5](releases/1.8.5.md) |
| Integra, Goggles 2: the picture ends, "Goggles rejected 0b/1a: d6" | After a lost connection the goggles refuse a new one for a while | `orchestrator/bridge_goggles2.py` `SessionHeld` | `tests/test_bridge_b082_capture_restart.py` | 1.8.6 waits and tries again for about a minute | [1.8.6](releases/1.8.6.md) |

- **DJI Goggles N3, "No video encoder found":** repaired in 1.10.1, see [the release notes](releases/1.10.1.md). The
  places in the code for the N3 are in [agent-map.md](agent-map.md).
- **What is still open** in the newest version: "Known open problems" in [STATUS.md](STATUS.md) and the
  [issues](https://github.com/AndriiShramko/shramko-goggles-link/issues). An open issue can be repaired already: look at
  its last comments and at the release notes first.
- **Your copy from source does not start:** `No module named 'usb'`, `ffmpeg not found` or `adb was not found` mean that
  something from [the list](your-own-copy.md#what-you-need) is missing. A window that opens in the browser means that
  `pywebview` is missing.

This list is ours: a pull request from outside does not change it, we add the row after the repair is in.
