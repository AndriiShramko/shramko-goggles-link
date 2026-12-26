# Lane 186-queue-freeze (after 1.8.5)

Branch `lane/186-queue-freeze` from c1ffce3d. One defect: the picture on Goggles 3 stands still for 0.2-0.9 s because the
sender's own queue drops a picture. Input: `C:/dev/ggl-wt/capture-gaps.md` (analysis of 22.12.2026, not in the repo).
No goggles, USB, adb, build or GitHub write besides pushing this branch.

## Status

- [x] Claim checked in the code: it holds. `FreshQueue.pick` counted `newer x period` as age on the ffmpeg path, limit 2
  periods + 3 ms, so 4 pictures waiting (3 newer = 3 periods) lost one whatever their real age; `need_idr` then drops
  up to the next key.
- [x] First version ba1de7c4, second bb6fb7e8: both reviewed, both FIX (`C:/dev/ggl-wt/186-queue-freeze-review.md`).
- [x] **Third version, this one: the lead's FALLBACK.** Above 75 pictures a second 1.8.5's rule, unchanged. Up to 75 on
  Goggles 3 with the Eyepiece receiver a burst may go out within a budget of late pictures.
- [x] Log lines (`freeze_line`, `wait_note`) and cause word `queue` (`flow_cause`).
- [x] Replay `tests/u186_replay.py`, search against 1.8.5 `tests/u186_search.py`, tests `tests/test_186_queue_freeze.py`.
- [x] Negative control on bb6fb7e8 and on c1ffce3d: NEG OK both. 42 mutations of the new code, all caught. Affected test
  files, three parts: 305 passed and 1 skipped, 95 passed, 95 passed; ruff clean. Not run: gates, whole suite, builds, anything live.
- [ ] Live check on Goggles 3 (below).

## The review's findings

First review (ba1de7c4): a burst stayed a minute in the goggles' display queue at 100 fps (confirmed; now that rate has
1.8.5's rule again); a too slow link was called `queue` (fixed: a drop is the link's when the send before it took over
half a period); "the goggles showed" was the hand-over, not the panel (the replay ends at the panel); gap lines had no
limit (6 a minute, and a gap over an encoder restart gets one line).

Delta review (bb6fb7e8):

- **D1, HIGH, at 100 fps some patterns got worse than 1.8.5: confirmed, closed by the fallback.** My own search found more of
  them: 151 of 600 random patterns stood still longer, the worst by 52 s a minute. A repaired rule for 100 fps (drop only
  where 1.8.5 drops, a budget for the rest) came down to 2 of 3,000 worse in still and 5 of 3,000 in p95, but it gained
  only 0.2 s a minute on average (19.3 -> 19.1). Not worth a rule that is not clean.
- **D2, MEDIUM, a wrong panel rate learned from two lines: confirmed, the learning is gone.** The count runs at 100.08 Hz always. In
  303 recorded runs 3 to 5 % of the receiver's lines show 2 or more waiting. What a line can do now: see that a burst 1.8.5 would
  have dropped still stands there. Then the drop is made up for and 1.8.5's rule holds for 6 lines (about a minute), 12 the
  next time and so on, until a burst is seen gone.
- **D3, LOW, six surviving mutations: closed.** Three belonged to code that is gone, the others have tests.
- **The 2 of 673 worse runs at 60 fps:** links that cannot carry the stream or hardly, with 120 holes of 0.2 s a minute: writes of 1.3
  periods a picture (still 51.1 -> 52.4 s a minute) and a 64 KB socket at 1.02 of the stream (57.0 -> 58.2). The catch-up
  sent late pictures there and paid with a key. Both now give exactly 1.8.5's result: the budget is empty there.

Left as it is: `time.monotonic` of Python before 3.13 on Windows steps by 15.6 ms, which can read as a slow link; the
installer brings 3.13, only runs from source on an older Python are touched.

## Design

1.8.5's expression in `FreshQueue.pick` is untouched: a picture is late when it waited over 2 periods, or has more than 2
periods and 3 ms of pictures behind it. New is one question after it, `_late`, and only when all of this holds: the ffmpeg path
with read times, Goggles 3 with the Eyepiece receiver (`PanelLead`), at most 75 pictures a second (`PANEL_FPS_MAX`). A
picture 1.8.5 lets out goes out. One it would drop may still go out:

- if no key picture waits behind it and at most 12 pictures do (the receiver holds 16 and throws all away at the 17th);
- while the queue drains: over 2 periods old for 50 ms at most, each send under half a period, never over 100 ms old;
- if the budget holds all late pictures it will make. Late = more than 2.6 refreshes of the panel from its turn, about 35 ms
  from the read. Counted are those waiting and those still to come until the panel has caught up. Each picture sent adds 0.02
  (`LATE_SHARE`), one key period is the most it can hold, it starts empty. Late pictures nobody paid for (a write that
  stood still) are taken off too.

Why a budget: p95 has room for 5 % late pictures and no more. Why it starts empty: with a full one a short run could be worse.
A burst of 6 at 60 fps costs 7.3 of it, so one every 6 s is free, 43 a minute are not.

Where the panel's count comes from: the goggles put every decoded picture into a display queue of 6, one per refresh, and never
skip. At 60 fps a burst is gone from it in 0.1 s, at 100 fps in a minute. That is why the limit is at 75 fps: the 100 fps case
belongs to the receiver, which would have to show the newest picture when more than one or two wait.

Log: `Low picture rate: picture frozen 907 ms at 6.8 s: the sender's queue dropped ...`, once per gap of 100 ms or more,
through `on_stats`. It starts with the low-rate prefix on purpose: the launcher always logs that, `deadman.FLOW_LINES`
never takes it for progress, `gui/stream.LOW_RATE_LINE` does not match it. The send line's new part stands in front of
`stats_tail`, because `timeline.STATS_TAIL` ends the line. A gap above 75 fps says it plainly: `Above 75 pictures a second the queue keeps the rule of 1.8.5.`

## Nobody worse than 1.8.5: the search

`python -X utf8 tests/u186_search.py --runs 1500 --first-seed 20001 --grid`, 6 processes. Simulation only. Worse = over 1 s a minute more
still picture (gaps over 100 ms on the panel), or a p95 from the read to the panel over 5 ms higher and over 35 ms. Random =
60 s, holes of 12 to 250 ms, 0 to 193 a minute, good, slow, buffered, standing and holding links. Grid = holes of 20 to 100 ms in
steps of 5, three seeds, 51 runs a line.

| Patterns | runs | worse in still | worse in p95 | mean still a minute | mean p95 |
|---|---|---|---|---|---|
| 60 fps, random | 1500 | 0 | 5, worst +22 ms | 14.3 -> 13.1 s | 32 -> 32 ms |
| 60 fps, grid, 10 a minute | 51 | 0 | 0 | 2.0 -> 0.1 s | 14 -> 14 ms |
| 60 fps, grid, 43 a minute | 51 | 0 | 0 | 8.9 -> 5.2 s | 14 -> 15 ms |
| 60 fps, grid, 193 a minute | 51 | 0 | 0 | 22.1 -> 20.5 s | 18 -> 20 ms |
| 75 fps, random | 600 | 0 | 0 | 16.6 -> 15.5 s | 30 -> 31 ms |
| 100 fps, random | 1500 | 0 | 0 | 19.1 -> 19.1 s | 39 -> 39 ms |
| 100 fps, grid, all three | 153 | 0 | 0 | the same | the same |

- At 90, 100 and 120 fps 600 random patterns each give the same pictures at the same times and the same counters as c1ffce3d.
- The worst: seed 20496, 90 holes of 91 ms a minute and bytes held for 91 ms ten times a minute: p95 14 -> 36 ms, still 27.0 ->
  23.6 s. The three worst are such links: the write returns, the bytes come late, and the sender cannot see it.
- The review's own patterns in the review's own model, links that carry the stream: 60 fps 599 runs, worse in still 1 (120 holes of
  234 ms a minute through a 1 MB socket, 41.1 -> 42.9 s), in p95 4 (worst +28 ms, held bytes), mean still 14.5 -> 13.6; bb6fb7e8 had
  134 worse in p95. 100 fps 610 runs, none.

**What it costs.** bb6fb7e8 took nearly all of the still time away at 60 fps, and broke the p95 rule for it in 154 of 600 patterns.
This rule keeps p95 and gives back part of the gain where holes are many. 60 fps, 10 minutes, one seed, p95 / still a minute:

| Holes | 1.8.5 | bb6fb7e8 | now |
|---|---|---|---|
| 10 a minute of 64 ms | 14 / 3.5 s | 14 / 0 | 14 / 0 |
| 10 of 100 ms | 14 / 5.0 | 14 / 0.5 | 14 / 0.5 |
| 43 of 64 ms | 14 / 15.0 | 23 / 0 | 19 / 2.7 |
| 43 of 100 ms | 14 / 18.0 | 43 / 2.4 | 14 / 14.9 |
| 193 of 64 ms | 18 / 40.0 | 38 / 0 | 25 / 37.8 |

One number moves it, `LATE_SHARE`; grid at 43 a minute, and runs worse in p95 (none in still at any of them):

| `LATE_SHARE` | still a minute (1.8.5: 8.9) | worse in p95 |
|---|---|---|
| 0.02 (now) | 5.2 s | 5 of 2000 |
| 0.03 | 3.9 s | 13 of 2000 |
| 0.04 | 2.6 s | 18 of 1500 |
| no limit | 0.2 s | 10 of 51 in the grid |

**A panel at 60 Hz** (not seen so far: 8 recorded logs measure the refresh, all 8 ran at 100 Hz). A burst never leaves the display
queue there. The first one stands for up to one line of the receiver, 10 s at about 100 ms, then it is dropped and 1.8.5's rule
holds for longer and longer. In still nobody is worse; **in p95 142 of 600 runs of 60 s are**, because 10 s of 60 are late. Over
an hour with holes of 64 to 150 ms the median stays 16 ms; p95 is 66 ms as before with 64 ms holes and 17-49 against 17-32 ms
with longer ones. The sender cannot know the setting before the first burst.

**Ways out for the many holes and for 100 fps, neither built:**
- **On this PC:** pictures nothing refers to, so a burst can be thinned without waiting for a key. `-nonref_p 1` of h264_nvenc
  does not give them: tried on 22.12.2026, ignored without a message (branch `lane/186-nonref`, `186-nonref.md`). Temporal layers of NVENC might, but
  the shipped ffmpeg has no option for them.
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

Question: are the still pictures gone at 60 fps, and does nothing stand in the display queue after a burst? At 100 fps there is
nothing new to see: the rule is 1.8.5's.

**Rig.** Python 3.13 or newer (the clock, above) with `psutil` for the hold tool. This PC's monitor at 1920x1080, 60 Hz is enough.

Two trees: `git worktree add C:\dev\ggl-wt\live-185 v1.8.5` and this branch. The hold tool is always this branch's. First
console, in the tree under test (PowerShell; `--fps=60` with the equals sign, `--fps 60` is ignored by the launcher):

    $env:SHRAMKO_RX_METRICS = '1'
    python -X utf8 shramko_goggles_link.py --cli --fps=60

Something that moves at the screen's full rate, second console: `ffplay -f lavfi -i testsrc2=size=1920x1080:rate=60`. After
READY and one quiet minute (the budget starts empty), third console, in this branch's tree; it holds only the ffmpeg of our
own sender:

    python -X utf8 tests\u186_hold.py --ms 100 --every 10 --minutes 5

Order: 1.8.5, branch, 1.8.5, branch, 7 minutes each. Then one run of the branch with `--fps=100`: a `picture frozen` line there must end
with `Above 75 pictures a second the queue keeps the rule of 1.8.5.`

| Line in the run log | 1.8.5 | this branch, 60 fps |
|---|---|---|
| send line `most at once` (branch only) | - | 4 or more after a hold, else the check proves nothing |
| holds after which the picture stands (branch: `picture frozen` lines; 1.8.5: by eye, or `late-dropped`) | replay: 150 of 150 | replay: 0 of 150 |
| `late-dropped` | grows at the holds | about 0 |
| `dispout[M]: push→latch p50` (3 s windows) | 5-7 ms | 5-7 ms again one window after the hold |
| `dispout: pushed - returned - reclaimed` | 2 | 2; 5 or more in most lines = the panel does not drain, tell the lead |

## Not verified

- The real arrival times of dropped pictures (no row in any recording); r3 and a3 may have had another trigger.
- A process that stalls (cause 4) for over 100 ms still costs a drop, and `measured cause: link` can then be wrong: the queue
  sees how long the sender was away, not why.
- Nothing of this has run on goggles: the count, its correction by the receiver's lines and the way the display queue drains are
  from the receiver's source and from recorded logs.
- How often holes come on users' PCs, and how long they are: the 43 and 193 a minute are from one experiment on one PC.
- The `sck` path on macOS uses the same rule; only simulated.

## Cost notes

- Most turns went into the tests of other lanes that pinned the count rule or used the ffmpeg queue for the native helper, and
  into the drain rule (a deadline alone let a slow link send late pictures for 50 ms). A list of tests that build a FreshQueue
  without `on_need_idr`, and the receiver's queue size in `docs/agent-map.md`, would have saved both.
- Phase 2: most turns went into the budget rule. Three versions looked right on one seed and were wrong on others or minute by
  minute; an ablation script (each rule taken out, 3 seeds) found a guard of mine that switched the whole rule off, and
  two rules that did nothing. Writing that script first would have saved about ten turns.
- Phase 3: most turns went into the rule for 100 fps, which was then not used. The search against 1.8.5 came before the rule this time and
  showed it early; stopping at the first sweep that was not clean would have saved about half of the phase. Keeping 1.8.5's
  expression as it was and asking one question after it let five test files of other lanes go back to their 1.8.5 text.
