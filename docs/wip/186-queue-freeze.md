# Lane 186-queue-freeze (after 1.8.5)

Branch `lane/186-queue-freeze` from c1ffce3d. One defect: the picture on Goggles 3 stands still for 0.2-0.9 s because the
sender's own queue drops a picture. Input: `C:/dev/ggl-wt/capture-gaps.md` (analysis of 22.12.2026, not in the repo).
No goggles, USB, adb, build or GitHub write besides pushing this branch.

## Status

- [x] Claim checked in the code: it holds. `FreshQueue.pick` counted `newer x period` as age on the ffmpeg path, limit 2
  periods + 3 ms, so 4 pictures waiting (3 newer = 3 periods) lost one whatever their real age; `need_idr` then drops
  up to the next key.
- [x] Fix in `eyepiece-pc/eyepiece_pc.py` (`FreshQueue._backlog`, constants at `CATCH_UP_S`).
- [x] Log lines (`freeze_line`, `wait_note`) and cause word `queue` (`flow_cause`).
- [x] Replay `tests/u186_replay.py`, tests `tests/test_186_queue_freeze.py`, data `tests/data/u186_gaps.csv`.
- [x] Bridge read: no such trap (below).
- [x] Experiment capgap.py, 22.12.2026 16:39-16:42, result below. Liftoff closed, monitor back at 3840x2160 at 30 Hz.
- [x] Independent review of ba1de7c4: FIX (`C:/dev/ggl-wt/186-queue-freeze-review.md`). Its findings, below, are answered.
- [x] Negative control on ba1de7c4 and on c1ffce3d: NEG OK both. 22 mutations of the new rules, each caught in the end.
  Affected test files, three parts: 281 passed and 1 skipped, 237 passed, 83 passed; ruff clean. Not run: gates, whole
  suite, builds, anything live.
- [ ] Delta review; then the live check on Goggles 3 (below).

## The review's findings

1. HIGH, a burst stays about a minute in the goggles' display queue at 100 fps: **confirmed on a model built from the
   receiver source, fixed on this PC** (Design, "Ahead of the panel"). Refuted in one detail: pictures 7 to 12 of a burst
   are not sent for nothing. The display refuses them, but they are decoded and keep the reference chain whole.
2. MEDIUM, a too slow link was called `queue` and the window's cable hint was gone: **confirmed, fixed**. A drop counts as
   the link's when the send before it took more than half a period (was: more than 2 periods). In the review's model
   writes of 1.05 to 2.2 periods and a 256 KB socket drained at 0.9 of the stream read `link` at 60 and 100 fps, 14 of 14;
   43 and 193 holes over a good link read `queue`. The stub in `tests/test_b006_low_fps_182.py` no longer sets the
   answer; the real queue is tested through `flow_cause` to `gui/stream.LOW_RATE_LINE`.
3. MEDIUM, "the goggles showed": **confirmed, corrected**. EP_FRAME is the hand-over to the display queue, not the panel.
   The replay now ends at the panel's refresh, and the latency bounds in `tests/test_186_queue_freeze.py` are from the
   read on this PC to that refresh.
4. LOW, gap lines: **fixed**. An open gap goes on over an encoder restart and says so; 6 lines a minute at most, the next
   one says how many were left out and how long they were.

Left as it is: the review's note on the clock. `time.monotonic` of Python before 3.13 on Windows steps by 15.6 ms, which can
read as a slow link; the installer brings 3.13, only runs from source on an older Python are touched.

## Design

A picture is late by the time it really waited in the queue, not by how many stand behind it. Up to 2 periods: it goes
out. Longer: it still goes out while the queue drains (the send before took less than half a period), for 50 ms from the
first such picture (`CATCH_UP_S`) and never older than 100 ms (`CATCH_UP_AGE_S`); a queue still behind after that is a
standing one and is cut. More than 12 waiting
(`BURST_MAX`) are cut: the receiver holds 16 and throws all away at the 17th. The last picture waiting always goes.
Why: a send takes 0.4 ms (p50, 2 ms at most, 302,000 pictures), so a burst is gone in a few ms, while a drop on this path
costs the picture up to the next key (1 a second). Only the ffmpeg path with read times changed (default framing, also
macOS `sck`); `--framing flv` keeps its 2 periods of capture age, the native helper everything.

What a drop still costs: the wait for the next key by time, up to 1 s. ffmpeg cannot be asked for a key while it runs;
more keys cost bitrate. It is shorter now when a key picture is among the last 100 ms waiting (before: 33 ms at 60 fps).

**Ahead of the panel (`PanelLead`, `FreshQueue._ahead`, constants at `PANEL_HZ`).** The goggles put every decoded picture into
a display queue of 6, one per refresh, and never skip. The panel makes 100.08 refreshes a second, so at 100 fps a burst
leaves that queue by 0.08 pictures a second. The sender counts how many pictures the panel still has to show, and the
receiver's own line (`dispout: pushed N, returned N, reclaimed`, one per 600 pictures, in every run) puts the count right,
the panel's rate too. A lead the panel works off within 0.25 s is left alone (60 fps). Else that many pictures are left out
right before the next key picture, where nothing refers to them. Late pictures until then use up a budget (`LATE_SHARE`,
2 % of all, one key period in store); when it is empty the rest up to the key is dropped.

Changed on purpose: the rule of d4c10e46 "at most 10 ms over 2 periods" was a bound on the guess. A picture may now
really wait up to 100 ms, but only in a queue that is empty again within 50 ms.

Log: `Low picture rate: picture frozen 907 ms at 6.8 s: the sender's queue dropped ...`, once per gap of 100 ms or more,
through `on_stats`. It starts with the low-rate prefix on purpose: the launcher always logs that, `deadman.FLOW_LINES`
never takes it for progress, `gui/stream.LOW_RATE_LINE` does not match it. The send line's new part stands in front of
`stats_tail`, because `timeline.STATS_TAIL` ends the line.

## Replay: from the read on this PC to the panel

`python -X utf8 tests/u186_replay.py` (all cases, c1ffce3d, ba1de7c4 and this tree). Median / p95 / p99 in ms; seconds of
still picture a minute (gaps over 100 ms); longest still picture in ms. Holes: 5 minutes, mean of 3 seeds. Not in these
numbers: capture, encoder and the panel itself.

| Case | old c1ffce3d | first ba1de7c4 | new |
|---|---|---|---|
| 100 fps, one burst of 60 ms | 10 / 15 / 15; 0.7 s; 679 | 38 / 59 / 61; 0; 70 | 10 / 15 / 16; 0; 70 |
| 100 fps, 43 holes a minute of 50 ms | 10 / 15 / 25; 17.8 s; 2988 | 53 / 59 / 61; 0; 60 | 10 / 16 / 53; 15.0 s; 979 |
| 100 fps, 43 of 64 ms | 10 / 15 / 28; 17.9 s; 2038 | 57 / 62 / 65; 0; 70 | 10 / 16 / 58; 14.7 s; 979 |
| 100 fps, 193 of 64 ms | 11 / 21 / 33; 44.1 s; 2868 | 57 / 64 / 70; 0; 70 | 11 / 28 / 58; 39.5 s; 1029 |
| 60 fps, one burst of 60 ms | 9 / 14 / 14; 0; 80 | the same | the same |
| 60 fps, 43 of 64 ms | 9 / 14 / 18; 14.9 s; 1998 | 10 / 23 / 39; 0; 80 | the same as first |
| 60 fps, 193 of 64 ms | 9 / 16 / 33; 40.5 s; 2978 | 11 / 38 / 43; 0; 90 | 11 / 38 / 43; 0; 80 |
| 100 fps, link 1.1-1.9 periods a picture | 29-36 / 40-49 / 42-50; 46-56 s; 809-979 | 30-41 / 40-58 / 44-60; 45-55 s; 799-959 | the same as first |
| 60 fps, link 1.1-1.9 | 43-56 / 59-74 / 62-75; 38-54 s; 669-939 | 44-61 / 61-88 / 64-90; 37-53 s; 649-909 | the same as first |
| link stands still 0.3 / 1 / 3 s, both rates | 9-10 / 14-15 / 14-15; 370 / 1009-1019 / 3008-3018 | the same | the same |

A link that is too slow was over the owner's 60 ms at 60 fps before (p95 59-74) and is up to 15 ms worse now (61-88): the
price of letting a queue drain. It is a broken link either way, more than half of its time still.

**The review's own model** (`model.py`) on the same code, 100 fps, median / p95 / p99: 43 holes first 54 / 60 / 62, new
10 / 20 / 54, still 89.6 s (old) and 77.6 s (new) in 5 minutes; 193 holes first 57 / 64 / 71, new 10 / 29 / 60. The two agree
within 5 ms.

## The lead's three limits

- Back at the median within 1.5 s after one burst: 59 of 60 positions with the key on time (the worst 1.85 s). With keys up
  to 1 and 2 pictures off their time 97 % and 88 %; what stays then is mostly one picture (10 ms), up to 5 s.
- p95 at most 35 ms at 43 holes a minute, 100 fps: holds, 16 ms; in each of 30 single minutes too (worst 35).
- No still picture over 100 ms from a burst the link can carry: holds for a single burst and at 60 fps. **It does NOT hold at
  43 holes a minute and 100 fps**: 15 s of each minute stand still, the longest 0.98 s.

Why not all three: at 100 fps a burst is either late or still until the next key, half a second on average; 43 of them are
about 20 s a minute, and p95 allows 3 s of them late. By the lead's rule the latency limits are kept. The trade is one number:

| `LATE_SHARE` | median / p95 / p99 | still a minute | longest still |
|---|---|---|---|
| 0.02 (now) | 10 / 16 / 58 | 14.7 s | 979 ms |
| 1.0 | 12 / 62 / 65 | 0 | 90 ms |

Ways out, for the lead to decide, neither built:
- **On this PC:** pictures nothing refers to, so a burst can be thinned without waiting for a key. `-nonref_p 1` of h264_nvenc
  does not give them: tried on 22.12.2026, ignored without a message (`186-nonref.md`). Temporal layers of NVENC might, but
  the shipped ffmpeg has no option for them, and in the replay even they do not hold all three limits.
- **In the receiver:** let the display queue show the newest decoded picture when more than one or two wait, instead of one
  per refresh in order. Then a burst costs nothing on either side and `PanelLead` could go.

## Bridge (Integra, Goggles 2)

goggles-bridge f1530642 `engine.py:347,383-393`: a queue of 1 picture, the reader waits (`put(timeout=.1)` in a loop) until
it is taken, nothing is dropped for age or number. The only drop is a picture over the size limit. No change; the
files are pinned by hash anyway.

## Experiment: why pictures come together

`capgap.py` from the analysis, unchanged but for the tree it imports (this one). Before it 90 s without another test run
or ffmpeg; 21 samples during it found none. Six parts of 20 s, 60 Hz:

| Part | fps | grab holes a minute (longest) | read holes a minute | without a grab hole | reads with 3 / 4+ |
|---|---|---|---|---|---|
| S strip, game minimised | 60.0 | 0 (17 ms) | 0 | 0 | 0 / 0 |
| G menu in front | 59.7 | 0 (34 ms) | 43 | 43 | 0 / 0 |
| GS both | 60.0 | 0 (34 ms) | 0 | 0 | 0 / 0 |
| GS both | 59.9 | 0 (33 ms) | 0 | 0 | 0 / 0 |
| G menu in front | 58.1 | 0 (34 ms) | 193 | 193 | 0 / 0 |
| S strip, game minimised | 60.0 | 0 (17 ms) | 0 | 0 | 0 / 0 |

- ddagrab did not stand still in any part: cause 2 of the analysis is not what happened here. The holes of 50 ms and more
  are behind the grab, between it and the read: the encoder step, or the reader.
- They come only with the menu in front and nothing else moving. The game's load alone is not it (GS has it too), and our
  reader hardly (the same reader is clean in S and GS). Left: the encoder step while the game has the screen to itself.
- Not told apart: the strip gives a new picture at every refresh AND keeps the game from drawing straight to the screen.
  Not known: which of the two matters.
- No read brought 3 or more pictures, so the moment that made the old queue drop did not come up in these 40 s of G. How
  close together the pictures came after a hole is not in the script's output.
- A longer G run with a row per picture (`caprows.py`, scratchpad) was started once and gave no data: the monitor did not take
  the 1080p mode, and at 4K the encoder refuses this command. Not repeated: someone had used the PC seconds before.

## Live check on Goggles 3

Open question: whether the burst really stands in the display queue for a minute on 1.8.5's successor and is gone after a
second on this branch. Needs 100 new pictures a second.

**Rig.** Python 3.13 or newer (the clock, above) with `psutil` for the hold tool. This PC cannot do it from its screen: the monitor runs 3840x2160 at 30 Hz and offers 75 Hz at most. The test laptop
of L39-1 can: its screen is 1920x1080 at 165 Hz. If the laptop is not at hand, the last block replaces it on this PC with a
test picture made by ffmpeg at 100 fps (no screen, no grab; the rest of the path is the same).

Two trees: `git worktree add C:\dev\ggl-wt\live-185 v1.8.5` and this branch. The hold tool is always this branch's. First
console, in the tree under test (PowerShell; `--fps=100` with the equals sign, `--fps 100` is ignored by the launcher):

    $env:SHRAMKO_RX_METRICS = '1'
    python -X utf8 shramko_goggles_link.py --cli --fps=100

Something that moves at the screen's full rate, second console: `ffplay -f lavfi -i testsrc2=size=1920x1080:rate=165`. After
READY and one quiet minute, third console, in this branch's tree; it holds only the ffmpeg of our own sender:

    python -X utf8 tests\u186_hold.py --ms 60 --every 10 --minutes 5

Order: 1.8.5, branch, 1.8.5, branch, 7 minutes each. Then the same with the laptop's screen set to 60 Hz.

On this PC without the screen, in the tree under test, the rest as above:

    $env:SHRAMKO_RX_METRICS = '1'
    python -X utf8 orchestrator\deploy_goggles3.py --source test --fps 100

Read in the run log (second block: on the console):

| Line | 1.8.5 | this branch, 100 Hz | this branch, 60 Hz |
|---|---|---|---|
| send line `most at once` (branch only) | - | 4 or more after a hold, else the check proves nothing | the same |
| holds after which the picture stands over 100 ms (branch: `picture frozen` lines; 1.8.5: by eye, or `late-dropped`) | replay: 27-29 of 29 | replay: 6-16 of 29, none of 5 with `--every 60` | none |
| `late-dropped` | grows at the holds, the picture stands | grows by a few just before a key | about 0 |
| `dispout[M]: push→latch p50` (3 s windows) | 5-7 ms | higher in the window of a hold, 5-7 ms again two windows later | 5-7 ms |
| `dispout: pushed - returned - reclaimed` | 2 | 2, not 5 or 6 | 2 |

A burst every 10 s uses half a second of the budget and gets 0.2 s back, so after a few holds some bursts are dropped up to
the key. For the single burst alone take `--every 60` and 6 minutes: no `picture frozen` line may come. Replay of one burst
of 6 pictures every 10 / 20 / 30 / 60 s at 100 fps, share of bursts that freeze: old 97 / 100 / 100 / 100 %, new 37 / 11 / 7 /
0 %, p95 15 ms in all of them.

## Not verified

- The real arrival times of dropped pictures (no row in any recording); r3 and a3 may have had another trigger.
- A process that stalls (cause 4) for over 100 ms still costs a drop, and `measured cause: link` can then be wrong: the queue
  sees how long the sender was away, not why.
- Nothing of the panel part has run on real goggles: the count, its correction by the receiver's lines and the way the
  display queue drains are from the receiver's source and from 433 recorded logs, not from a run of this branch.
- A stream faster than the panel (`--fps=120`, or 100 fps on a panel that runs slower) keeps the display queue full, as in
  1.8.5: the rule leaves it alone, no drop would help.
- The `sck` path on macOS uses the same rule; only simulated.
- The tinkerglass receiver's own queue size (BURST_MAX is made for eyepiece_bridge's 16).

## Cost notes

- Most turns went into the tests of other lanes that pinned the count rule or used the ffmpeg queue for the native helper, and
  into the drain rule (a deadline alone let a slow link send late pictures for 50 ms). A list of tests that build a FreshQueue
  without `on_need_idr`, and the receiver's queue size in `docs/agent-map.md`, would have saved both.
- Phase 2: most turns went into the budget rule. Three versions looked right on one seed and were wrong on others or minute by
  minute; an ablation script (each rule taken out, 3 seeds) found a guard of mine that switched the whole rule off, and
  two rules that did nothing. Writing that script first would have saved about ten turns.
