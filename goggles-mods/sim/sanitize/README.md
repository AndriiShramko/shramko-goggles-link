# Sanitizer and fuzz checks of the receiver (simulator)

A test tool for every change to the goggles receiver. Nothing here is deployed to goggles, and nothing here talks to goggles: the bridge runs on the PC, on `127.0.0.1`, on a port that is not the goggles' one (below).

`sanitize.sh` builds `eyepiece_bridge` (natartos `f51ba1d`, with or without patches) together with the simulator's `fake_hal.c` for x86-64 Linux / WSL2 with clang. It makes three builds and runs each against the simulator:

| Build | Finds |
|---|---|
| AddressSanitizer + LeakSanitizer + UBSan | use after free, double free, out-of-bounds access, leaks at exit, undefined behaviour |
| ThreadSanitizer | data races between the bridge's threads, lock-order inversions, crashes |
| plain, under valgrind | invalid reads/writes/frees, definite and indirect leaks |

Each build runs:
- the scenarios its bridge understands, with `../sim_client.py`:
  - all bridges: plain stream, five reconnects and a killed sender;
  - patched bridges also: `-W`, pacing, pacing overload, `-X -Y` window steering with simulated head poses, and `-R 10`;
  - patched bridges also check that `-R 11` is refused;
- `fuzz_client.py`: 28 cases of malformed or edge-case Eyepiece messages (short, empty, oversized, truncated, 200 random headers, bad stream sizes, NaN views, abortive closes). After each one the bridge must still answer: EP_INFO arrives, and a PING gets a PONG. The last case is EP_OP_QUIT, and the bridge must end on it. The bytes are the same in every run.

`lsan_exit.h` runs LeakSanitizer before the bridge's `_exit()`, which otherwise skips the leak check. `tsan_sum.py` lists ThreadSanitizer reports once per place.

## Run it

In Linux x86-64 or WSL2, with bash, coreutils (`timeout`), tar, git, python3 and clang with its sanitizer runtimes; valgrind for that build. The bridge also needs this repository's `eyepiece-pc/ep_protocol.py` (for the clients) and `goggles-mods/sim/`.

```bash
SRC=/path/to/natartos bash goggles-mods/sim/sanitize/sanitize.sh                  # the low-latency patches
SRC=/path/to/natartos bash goggles-mods/sim/sanitize/sanitize.sh --stock          # the shipped receiver
SRC=/path/to/natartos bash goggles-mods/sim/sanitize/sanitize.sh --patches DIR    # any other patch folder
SRC=/path/to/natartos bash goggles-mods/sim/sanitize/sanitize.sh asan             # one build only
```

- `SRC` is a natartos checkout that has `f51ba1d`; it is not changed. On Windows, `scripts/fetch_upstreams.ps1` makes one. On Linux, `f51ba1d` comes from natartos pull request #5:
  ```bash
  git clone https://github.com/grom-labs/natartos.git && git -C natartos fetch origin pull/5/head
  ```
  `sanitize.sh` exports `f51ba1d` to `$OUT/src` and applies the patches there.
- `OUT` keeps the logs: sanitizer reports, valgrind logs, the bridge and client logs per scenario. The default is a new folder under `/tmp`, which WSL may clear when it restarts.
- `PORT` is the TCP port on `127.0.0.1`. The default is 42450. 42420 is refused: it is the goggles' port, and `adb forward` maps it to the PC, so a test bridge that could not bind there would send these messages to real goggles. A port that already answers stops the run in the same way.

The last line is `sanitize: PASS` (exit 0) or `sanitize: FAIL` (exit 1), with a `FAIL:` line for each problem. A run fails on:
- any AddressSanitizer, LeakSanitizer or UBSan report;
- a ThreadSanitizer error, such as a crash;
- any valgrind error, or a definite or indirect leak;
- a bridge that does not start, is gone before the end of its scenario, does not end on SIGTERM or on EP_OP_QUIT, or ends with a status other than 0, as after an `abort()` (66 is allowed in the ThreadSanitizer build: it means races were listed);
- a scenario client that does not end with 0;
- a fuzz case after which the bridge stops answering;
- a patched bridge that takes `-R 11`.

ThreadSanitizer data races are listed but do not fail a run, because the shipped `f51ba1d` already has some. The list changes a little from run to run, so compare the lists of a few runs before and after a change.

ThreadSanitizer also makes the bridge 5-15 times slower. While it symbolizes a report, the bridge's threads can stall for many seconds. In one overload run here, symbolizing reports left a single picture latched out of 16 sent. Without symbolizing, 27.7 % were latched, as expected at 360 fps on a 100 Hz display. So in that build:
- the fuzz client waits up to 30 s for an answer (5 s in the others);
- the bridge gets 60 s to end on SIGTERM (15 s in the others);
- the scenarios' latency numbers mean nothing.

## Results on f51ba1d (WSL2, Ubuntu clang 21.1.8, valgrind 3.26.0)

| Receiver | AddressSanitizer + LeakSanitizer + UBSan | valgrind | Fuzz, 28 cases | Run |
|---|---|---|---|---|
| shipped (`--stock`) | double free in `serve_client()` | 3 invalid frees in `serve_client()` | ASan build: the bridge aborts at case 3 (EP_VIDEO with a payload of 0 bytes), and the 25 cases after it find no bridge. Other builds: none broke it. | FAIL |
| shipped + `natartos-f51ba1d-fixes/0001` | no report | no error, no leak | none broke it | PASS |
| the low-latency patches (`../../patches/natartos-f51ba1d/`, the default) | no report | no error, no leak | none broke it | PASS |

The three invalid frees are the EP_VIDEO messages with no access unit (payloads of 0, 5 and 12 bytes): the double free that `natartos-f51ba1d-fixes/0001` fixes. On the shipped receiver the ASan and valgrind bridges also end with a status other than 0 (1 and 99).

ThreadSanitizer listed data races at 8 places on the shipped receiver, 8 with the fix and 9 with the low-latency patches, and no other report. All are on data that `f51ba1d` already shares between threads without a lock:
- `g_exit`, written by the signal handler and `serve_client()`, read by the pose and stats threads;
- the queue counters `g_qn` and `g_dropped`, read for the stats line in `hw_frame()` while the queue functions change them;
- `g_tring` and `g_pose_count`;
- the frame buffer, which `fbout_fill()` writes from two threads;
- on the shipped receiver, also a display queue entry in `dispout.c` (`on_pop()` against `dispout_push()`). It was not seen in the runs with the low-latency patches.

The patches add no variable to this list. In their build the decode thread takes from the queue in `q_take_locked()`, where `f51ba1d` does it inline in `decode_thread()`.
