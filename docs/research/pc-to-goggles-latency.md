# Measuring PC-screen-to-goggles latency at home

Research note for [issue #34](https://github.com/AndriiShramko/shramko-goggles-link/issues/34).
Snapshot: upstream `main` @ `52c0b482` (2026-12-18); sources retrieved 2026-12-19. Methodology
research note: **no new measurements are presented here** — nothing in this document was measured
on goggles by us, and it adds no latency number to the README or the program.

Scope: direction **PC screen → goggles eyepiece**, through the running program (glass-to-glass).
Not the drone-camera path. Read-only: the method needs filming + normal program use, no commands
to goggles. Anyone trying it is invited by the issue to post raw numbers and the method.

## What exactly is measured (quantity, events, boundary)

Measurand: **L = t_eyepiece − t_monitor**, where `t_monitor` is the instant the monitor panel's
light changes for a stimulus transition, and `t_eyepiece` is the instant the same transition's
light leaves the goggles eyepiece, with the program streaming its normal PC-screen path. One
camera filming both regions measures this *difference of two display paths*.

| Stage | Path it belongs to | Effect on L = t_eyepiece − t_monitor |
|---|---|---|
| GPU render / game frame before the monitor | upstream of both optical endpoints | not part of either display's light path; the start event is the monitor's light, not GPU submission |
| Monitor input lag + monitor panel latch / scan-out / OLED response | t_monitor (the start event) | part of the **subtracted** monitor path; a larger monitor lag *shortens* L (see the boundary caution below) |
| Program capture (ddagrab/SCK/etc.) | eyepiece path | may begin **before** the monitor lights (capture-before-display); program stages need not fall entirely between the two optical endpoints |
| Encode (NVENC/QSV/AMF/x264/VTB) + VBV buffering | eyepiece path | adds to t_eyepiece |
| USB transport + adb forward / bridge | eyepiece path | adds to t_eyepiece |
| Goggles decode + display queue | eyepiece path | adds to t_eyepiece |
| Goggles panel latch / scan-out / OLED response | t_eyepiece (the end event) | part of the eyepiece light path; not separately visible to the camera |
| Camera's own latency | both regions equally | cancels — one camera, both regions, same frames |
| Drone camera → goggles/host path | out of scope | a different question |

Two boundary cautions the method cannot see:

- **L is not necessarily the program's full internal processing delay.** The program captures the
  composed frame *before the monitor panel has lit it* (capture and scan-out are different paths
  from the same frame), so part of the pipeline clock starts earlier than the camera's start
  event. A large monitor input lag therefore *shortens* L; a negative L is possible in principle
  (§ Invalid measurements). L is the monitor→eyepiece path difference, nothing more.
- Software timers (the program's own stats, `tools/latprobe` segments A/B/C, browser tests)
  measure **other boundaries** and are not glass-to-glass: latprobe stops at the display push,
  not at panel light ([t2-c plan](../wip/train-plan/t2-c-latprobe.md),
  [measure.py](../../tools/integra-measure/measure.py): "Latency to the goggles' screen is NOT
  measured here"). Software timers stop before panel light; the two home methods that *do* include
  the panel's light are the camera (Method 1) and the two-sensor photodiode rig (Method 2), both
  reading the optical endpoints.

## Method 1 (primary): one phone camera filming both screens

1. **Equipment:** a phone or action camera with 240 fps slow-motion (120 fps acceptable), a
   tripod or fixed rest, your normal PC + goggles + the released program, a data cable. Nothing
   to buy. Upstream has filmed the screen and the eyepiece together with a GoPro: the 1.6.4
   delay measurement at 100 pictures per second ([1.6.4 notes](../releases/1.6.4.md)) and a
   HERO13 checkerboard camera check ([train-2 G8](https://github.com/AndriiShramko/shramko-goggles-link/blob/52c0b48274dfc5f0010b4bfc2347fa225ebf4137/docs/wip/train-2-g8.md#L176)).
   A 240 fps counter-strip camera stand with 4.2 ms resolution is planned
   ([t2-c plan, stage 4](../wip/train-plan/t2-c-latprobe.md); not run at the baseline).
2. Start the program normally and let the picture stabilise in the goggles. Goggles on a stand,
   not worn (the repo's own live checks film a goggles on a desk).
3. **Stimulus** on the streamed monitor: a large high-contrast change — a full-screen black↔white
   flash, or one giant counter digit — changing about once per second. Any millisecond-timer page
   with a large digit works; owners of a source checkout can also draw
   `tools/latprobe/marker.py`'s counter strip (reference only; it needs no goggles). Vary the
   period slightly (e.g. 0.9–1.3 s) so transitions land at random camera phases.
4. **Geometry:** ONE camera frame contains both the monitor region and one eyepiece (macro
   distance, focused, reflections avoided). Put both regions at the **same height in the image**
   (rolling-shutter mitigation; the same-height rule also appears at
   [tembrica](https://tembrica.com/en/camera-lag-test)). Lock focus and exposure; use bright
   ambient light — short exposures need light
   ([geargeeks](https://geargeeksgaming.com/latency/measuring-latency)).
5. **Record** ≥10 transitions (about 15–30 s). Then verify the **actual capture frame rate from
   the file metadata**: slow-motion playback rate is not capture rate (a 240 fps clip read as its
   30 fps playback inflates every result ×8; Android tags and the iPhone ramp are the usual
   traps — [tembrica](https://tembrica.com/en/camera-lag-test), [toolkitgen
   guide](https://toolkitgen.com/guide/slowmo-video-input-lag-testing-guide)). Metadata that
   describes playback does not establish how often the camera actually took frames, and a
   variable-rate clip (such as the iPhone ramp) has no single rate. So also check the acquisition
   cadence over the segment you analyse: count camera frames across a long interval of a reference
   whose timing you know independently of the camera (for example many periods of a stimulus with
   a known period), and do it per segment for variable-rate footage. An on-screen millisecond
   timer is not a calibrated reference by itself: it is only as accurate as its source and
   changes only once per monitor refresh. If the capture rate cannot be verified, report no
   numbers at all.
6. **Step frame-by-frame.** For each transition record `k_monitor` = the first camera frame where
   the monitor region has fully changed, and `k_eyepiece` = the first frame where the eyepiece
   region has fully changed — **the same rule for both regions**.
7. **Compute** per transition: `L_i = (k_eyepiece − k_monitor) × 1000 / fps`.
8. **Report** every `L_i`, the median, min/max, n, exclusions with reasons, the resolution
   (1000/fps) and the conditions template below.

## Reading rule and computation

"Fully changed" = the region uniformly shows the new state (flash) or the new digit is completely
legible (counter). Partial or blurry frames do not count; a transition that never becomes readable
is invalid (§ Invalid measurements). With frame period `T = 1000/fps` and the first-fully-changed
rule, a transition happening at time t is registered at the next frame boundary —
`ceil(t/T)·T`. For an **ideal sharp transition sampled at exactly the stated fps**, the reading of
each transition is quantised to the frame grid, and the measured difference differs from the true
optical difference by **less than one camera frame** in absolute value. This is a bound on the
*sampling quantisation only* — see the next section for why total uncertainty is larger. The
first-fully-changed rule is this note's own rule. Upstream's planned stand states its
computation as "delay = counter difference / camera frame time, 4.2 ms resolution"
([t2-c plan](../wip/train-plan/t2-c-latprobe.md)); that stand had not been run at the baseline.

Resolution = `1000/fps`:

| Camera fps | Resolution T |
|---|---|
| 240 | 4.17 ms |
| 120 | 8.33 ms |
| 100 | 10.0 ms |
| 60 | 16.7 ms |

(Underlying arithmetic per [geargeeks](https://geargeeksgaming.com/latency/measuring-latency):
"frames x 4.17 ms at 240 fps … 8.33 ms at 120 fps". Upstream's published camera numbers were shot
at 100 fps → 10 ms resolution, [STATUS.md](../STATUS.md) "What 1.6.4 changes".)

## Resolution, accuracy, repeatability — three different things

- **Resolution** — the smallest difference the method can distinguish: one camera frame (table
  above). It is a property of the sampling, not of the goggles.
- **Accuracy** — closeness of L to the true monitor→eyepiece delay. Limited by *systematic*
  offsets that no sample count removes: rolling-shutter geometry vs screen scan-out order;
  exposure integration smearing the transition edge; a wrong or unverifiable fps; different
  legibility thresholds between the two regions. Mitigations: same image height, fixed geometry,
  short exposure + bright light, a verified capture rate, identical reading rule. The
  capture-before-display ordering of §boundary is **not** an error of the measurement: it is part
  of what L is (the monitor→eyepiece path difference), so the monitor and its settings go in the
  conditions table, not in the uncertainty.
- **Repeatability** — scatter between repeated transitions. Includes the quantisation scatter
  and real variation in the program's own pipeline (buffers, encoder pacing).

The **±1-frame bound applies to ideal sampling quantisation only. It is not the total measurement
uncertainty.** With randomised stimulus phase the quantisation error is zero-mean random, so
statistics over n transitions shrink its *scatter* (roughly ~1/√n for the mean), but the
single-shot quantisation bound stays, and no averaging removes the systematic offsets above.
A claim you may find around the web — that averaging ~10 phone trials "mathematically narrows the
standard error of the mean down to ±1.3 ms, matching laboratory photodiode accuracy" — conflates random scatter with quantisation
and systematic error; averaging does not approach photodiode accuracy.

For total uncertainty, report: the resolution (T), the spread you observed, n, and the systematic
offsets you could not rule out — not a single "±1 frame = total error".

## Frame rate and sample count: what we recommend and why

Recommendations are **practical guidance for home rigs, not statistical guarantees**: what they
buy you depends on the distribution of your own data.

- **Frame rate:** 240 fps where available (T = 4.2 ms — the resolution upstream's planned stand states);
  120 fps acceptable (T = 8.3 ms) with the consequence stated next to every number; 100 fps is
  what upstream's published camera runs used (T = 10 ms); 60 fps (T = 16.7 ms) only for coarse
  comparisons, clearly labelled.
- **Minimum ~10 transitions:** public precedent ([geargeeks](https://geargeeksgaming.com/latency/measuring-latency)
  "take the median of your ten attempts, **not the best**"; [screentest.dev](https://screentest.dev/input-lag-test);
  [tembrica](https://tembrica.com/en/camera-lag-test) "10–15 presses"). Enough to see the spread;
  little more than an anecdote statistically.
- **Recommended ≥30:** a stable median and a visible spread. Sampling behaviour differs by
  statistic, which is why one n does not fit all: the **mean** averages over rare buffer spikes
  (skew-sensitive); the **median** is robust to them but needs enough samples that its rank sits
  well inside the data; **high percentiles are order statistics near the tail** and are the
  least stable of the three at small n.
- **≥100 before quoting p95:** at n = 10 the "p95" is effectively the maximum; at n = 30 it is
  the 2nd–3rd largest value — one outlier moves it; at n ≈ 100 it sits several ranks below the
  maximum and stops tracking single failures. Upstream run discipline: 3×30 s runs per preset
  in the t2-c plan (planned), and camera runs judged run-by-run ("2 of 3 runs accepted",
  [g8.md](../wip/train-gui/g8.md)).
- Always report **median (p50), spread, min/max and n**; never report only the best
  transition or the best run; every number accompanied by its resolution.

## Invalid measurements and outliers

Definition of **spread**: `spread = max(L_i) − min(L_i)` over the valid set (the range; we report
it as a number and as multiples of T so readers can see what quantisation contributed).

| Case | Treatment |
|---|---|
| `L_i` negative (eyepiece region changed before the monitor region) | **Anomaly — keep it in the raw table and investigate; never exclude it just because the sign is negative, and never declare it physically impossible.** First check the reading (right regions? same image height? right fps? frame miscount?). A confirmed-procedural mistake excludes the transition **with that recorded reason**. If the procedure was sound, the negative value is data: it says the program path beat the monitor's light output — exactly what capture-before-scan-out predicts when monitor input lag is large (§boundary). Report it flagged, with the conditions, and treat the run as a path-order finding, not as a usable pipeline latency. |
| Region never fully readable | invalid — exclude with reason |
| Counter discontinuity / skipped stimulus value | invalid for that transition — the reading is mismatched (camera or stimulus dropped a value); record it |
| Dropped/duplicated camera frames (metadata/timebase discontinuity) | invalidate the affected transitions |
| capture rate not verified (§Method 1 step 5) | no numbers reported at all |
| A merely large value, well-formed | **keep** — it is data; the spread and distribution show it |

Report `n_valid`, `n_excluded`, and every exclusion's reason. Exclusion always requires a recorded
cause — sign alone is never one. Unexplained anomalies stay in the raw evidence and get reported;
do not average an *uninvestigated* value into the summary.

## Method 2 (optional): photodiodes for sub-millisecond work

Two photodiodes — one on the monitor region, one at the eyepiece — read by one device on a common
clock (microcontroller timers/ADC or an oscilloscope); the delay is the time between the two
sensor edges. Sub-ms resolution; no rolling-shutter or counting ambiguity. That sub-ms figure is
the *resolution* of a common-clock timer, **not a guaranteed total uncertainty**: the achievable
error is rig-dependent — the timer/ADC sample interval and clock stability, the offset between the
two channels' trigger thresholds and propagation delays, and the sensor placement at the two
optical endpoints. No independent hardware trial of this screen→goggles adaptation is reported
here; the two-sensor placement is a proposed adaptation of the published reference, not a qualified
project configuration. Published reference:
**OpenLDAT** — Dossena et al., *"OpenLDAT—A system for the measurement of display latency
metrics"*, J. Soc. Inf. Display 2022, [DOI 10.1002/jsid.1104](https://doi.org/10.1002/jsid.1104)
— peer-reviewed and self-buildable; single-channel commercial testers of this class (NVIDIA LDAT,
Leo Bodnar lag boxes) are described by the same practice pages
([screencheckpro](https://screencheckpro.com/input-lag-test),
[toolkitgen guide](https://toolkitgen.com/guide/slowmo-video-input-lag-testing-guide)).

Choose it when the difference you care about is below camera resolution (~< 5 ms at 240 fps) or
when automating long runs. It is **optional — no specialised equipment is required for Method 1**
and none is required to contribute to the issue. Boundary note: the two-sensor placement above
measures the same monitor→eyepiece quantity as Method 1; the classic single-photodiode
click-injection usage (LDAT-style) measures input→screen instead — a different boundary, label it.

## Existing tools and what they actually measure

| Tool | Boundary it measures | Usable for screen→goggles? | Source |
|---|---|---|---|
| Phone slow-mo frame counting (this doc) | monitor light → eyepiece light | yes — primary method | [geargeeks](https://geargeeksgaming.com/latency/measuring-latency), [screentest.dev](https://screentest.dev/input-lag-test) |
| Upstream [`tools/latprobe`](../../tools/latprobe/latprobe.py) (segments A/B/C + clock fit) | capture→send, send→receive, receive→display push; **not panel light** | complementary — the planned camera stand stage would add the panel | [t2-c plan](../wip/train-plan/t2-c-latprobe.md) |
| Upstream camera stand (planned in the t2-c plan, stage 4; not run at the baseline) | monitor → eyepiece, GoPro HERO13 at 240 fps | yes, once built — the same boundary as Method 1 | [t2-c plan](../wip/train-plan/t2-c-latprobe.md) |
| [SLATE](https://github.com/googleinterns/screen-latency-testing) (googleinterns, Apache-2.0, 2020) | OS keypress → screen (Android Camera2 slow-mo) | not directly — different boundary; an adaptation would need a screen-side stimulus and the eyepiece in frame | repo README ("… from the point operating system gets to know a key-press …") |
| Browser click timers / in-game overlays | input → present (+ one modelled scan-out), never panel light | no — excludes the display itself | [onlinehardwaretest](https://onlinehardwaretest.com/input-lag-test), [galaxyoftools](https://galaxyoftools.com/input-lag-test) |
| OpenLDAT / LDAT / Leo Bodnar class | configurable; input→screen, or screen-light with two-sensor placement | yes with the two-sensor placement of §Method 2 | [DOI 10.1002/jsid.1104](https://doi.org/10.1002/jsid.1104) |

No tool is required to run Method 1; a phone camera is the whole rig.

## What the display and the buffers do to the number

- **Monitor refresh** quantises when the stimulus actually appears (up to one refresh of onset
  phase jitter): randomise the stimulus period, and the phase scatter spreads over your samples
  instead of biasing them; the same effect exists on the goggles side.
- **Scan-out and rolling shutter:** a rolling-shutter camera visits image rows at different
  times; if the two regions sit at different heights, a vertical scan adds a height-dependent
  offset — hence the same-height rule.
- **Program-side buffering** (encoder VBV, queues) makes the distribution right-skewed: occasional
  late frames, rarely early ones. This is why the median is the headline and the tail is reported
  separately, and why "best run" is not a result.
- **Goggles panel latch/scan-out/OLED response** are inside L but not separately visible to the
  camera. Upstream's planning figure "at most ~30 ms" for the panel part is an **estimate, not a
  measurement** ([t2-c plan](../wip/train-plan/t2-c-latprobe.md); labelled EV-H, an estimate,
  in this note).
- A single number without spread hides all of the above; two identical medians with different
  spreads are different systems.

## Record your conditions (template)

| Field | Value |
|---|---|
| Program version + commit | |
| Goggles model + firmware (as the program reports it) | |
| Host OS + version | |
| GPU + encoder + preset | |
| Monitor model + refresh + resolution | |
| Cable / port | |
| Camera model + **verified** capture fps + exposure | |
| Stimulus type + period | |
| Geometry (regions same height? distance) | |
| Ambient light | |
| Goggles settings (brightness / diopter) | |
| Date + operator | |

## Comparing results fairly

- Same **boundary**, same **stimulus class**, same **reading rule** — or say what differs.
- A/B on one rig, one variable at a time ([geargeeks](https://geargeeksgaming.com/latency/measuring-latency)).
- Cross-system comparisons only with full conditions tables, stated resolution and uncertainty.
- State the resolution next to every number; a median from 100 fps footage (T = 10 ms) and one
  from 240 fps (T = 4.2 ms) are not directly comparable without that note.
- Compare distributions (median + spread + n), never a single best value.

## Worked example (invented numbers — not a measurement)

> **Invented numbers for illustration — not a measurement of any system.**

Rig: 240 fps → T = 4.1667 ms. **Twelve transitions recorded: ten valid (#1–#10 in the table) and
two excluded (#11 and #12, walked through below).** Reading rule of §Reading rule; the table lists
the ten retained observations:

| # | k_monitor | k_eyepiece | Δ frames | L_i (ms) |
|---|---|---|---|---|
| 1 | 100 | 111 | 11 | 45.8 |
| 2 | 148 | 158 | 10 | 41.7 |
| 3 | 201 | 212 | 11 | 45.8 |
| 4 | 255 | 267 | 12 | 50.0 |
| 5 | 302 | 313 | 11 | 45.8 |
| 6 | 361 | 371 | 10 | 41.7 |
| 7 | 410 | 421 | 11 | 45.8 |
| 8 | 466 | 477 | 11 | 45.8 |
| 9 | 512 | 524 | 12 | 50.0 |
| 10 | 570 | 581 | 11 | 45.8 |

`L_i = Δ × 1000/240`. Sorted (the ten valid): 41.7, 41.7, 45.8, 45.8, 45.8, 45.8, 45.8, 45.8, 50.0, 50.0.
**Median = 45.8 ms; min = 41.7; max = 50.0; spread (max − min) = 8.3 ms = 2 camera frames;
n_valid = 10** (of 12 recorded; n_excluded = 2 below). These statistics are computed from the ten
retained values only. Ideal sampling quantisation is bounded by ±1 frame (±4.2 ms) *per transition*
— that is quantisation, not the total uncertainty. A "p95" from n = 10 would be the maximum; do not
quote it (see §sample guidance).

Anomaly walkthrough (negative Δ): transition #11 reads `k_monitor = 300`, `k_eyepiece = 297`,
Δ = −3 frames → L = −12.5 ms. Per the rules: **keep it in the raw table** and investigate. The
sign alone proves nothing: a negative L can be real (§boundary). Nor can a height offset between
the regions explain it on its own: a rolling shutter reads every row of a frame within one frame
period, so a same-height violation moves a reading by less than one frame, while this value sits
14 frames from the run's typical +11. In this invented run the re-check finds a procedural cause:
stepping through the clip shows the picture shifting between frames 295 and 302 (the camera was
knocked), so neither region was read at a fixed position. The fixed-geometry rule was violated;
the exclusion has that recorded reason, and the transition is marked invalid-by-procedure. Had
the re-check found the procedure sound, −12.5 ms would **stay in the raw evidence and be reported
as a path-order observation** (the program beat the monitor's light output), not silently dropped
for its sign.

Exclusion walkthrough: transition #12 is motion-blurred and the digit never becomes legible →
invalid, recorded reason "unreadable". Together with #11 (excluded for the camera movement above),
the run has **n_valid = 10 and n_excluded = 2 of the 12 recorded**; the median/min/max/spread above
are recomputed from the ten retained values only. Report both exclusions with their reasons.

fps-error example: reading the same clip at its 30 fps playback rate instead of the 240 fps
capture rate multiplies every result by **8**.

## Reporting template

```
Conditions table (filled, from the template above)
Label: hardware / simulated / offline          ← which one this is
Raw per-transition table: k_monitor, k_eyepiece, Δ, L_i, include/exclude + reason
Summary: median, min, max, spread (= max − min), n_valid, n_excluded + reasons
Resolution: 1000/fps = __ ms; capture fps verified from: __
Uncertainty statement: quantisation bound ±1 frame per transition (ideal sampling),
  systematic offsets that remain for this rig: [rolling-shutter residual, exposure,
  fps calibration, legibility threshold]
  (the monitor's own lag is part of L's definition, not an uncertainty: record the monitor in
  the conditions table)
```

## What has already been measured upstream (attributed)

Both numbers below are the **maintainer's measurements on their own units**, cited with method and
limits — they are not general guarantees and this note adds no new number:

- Release 1.6.4 notes / STATUS: screen→eyepiece, GoPro at **100 pictures/s** (T = 10 ms), the
  owner's hybrid laptop, released file on the default Intel QSV encoder: **44.8 ms median /
  52.1 ms at 95%** ([releases/1.6.4.md:44](https://github.com/AndriiShramko/shramko-goggles-link/blob/52c0b48274dfc5f0010b4bfc2347fa225ebf4137/docs/releases/1.6.4.md#L44)).
- 1.6.0 G8 series: DJI Goggles Integra, the **G8 monitor comparison** (goggles vs PC monitor),
  **p50 84–88 ms, p95 about 105 ms** (camera; 2 of 3 runs accepted)
  ([g8.md:25](../wip/train-gui/g8.md)). The cited report supplies the verbal direction only
  ambiguously (the 1.6.0 release wording reverses it); treat these as the attributed G8
  monitor-comparison numbers, not as independent confirmation of an absolute stage latency.

Percentile convention used here: nearest-rank order statistics over the valid set (a quoted p95 is
the ceil(0.95·n)-th ordered value); percentile ranks depend on the estimator and on transition
independence, so quote them only with n and the convention, and never at small n as a stable tail.

Per the repo rule, no latency or speed number goes into the README or the program unless it was
measured on goggles; this methodology note puts none anywhere.

## Not confirmed by this methodology

A short list of what this note has **not** established (the issue asks for honest limits):

1. **Rig conditions are unconfirmed and device-dependent.** Phone capture-fps tags and ramps,
   rolling-shutter direction, exposure integration and the two regions' legibility thresholds vary
   by device; the rules contain that risk rather than remove it. For the optional two-sensor rig,
   the timer/ADC sample interval, clock stability and the two channels' threshold/propagation
   offsets are rig-dependent and are **not quantified here**.
2. **The magnitude of the systematic error is not measured.** The ±1-camera-frame bound applies to
   *ideal sampling quantisation only*; the total measurement uncertainty is larger and its actual
   size for any given rig is not established by this note (no new measured number is presented).
3. **No independent hardware trial.** Nothing here was measured on goggles by us; the method's
   practical usability on real equipment is unproven. The upstream camera numbers above are the
   maintainer's own measurements, cited with method and limits, not a validation of this procedure.
   Owner-run filming with raw numbers (SAT34-P1) is the gated path to first validation and is not
   authorised by this contribution.

## Maintenance and how to contribute a method or a report

- **Add a method or tool** only with: the boundary it measures, an error analysis (resolution vs
  systematic offsets), and links, dated. Tools evolve — a later survey replaces a row as a new
  dated row.
- **Post a measurement report** as a comment in
  [#34](https://github.com/AndriiShramko/shramko-goggles-link/issues/34) with raw per-transition
  numbers, the conditions table, the method, exclusions with reasons, and the hardware/simulated/
  offline label — measured numbers only from your own goggles. Keep serials, paths and account
  names out (research-note rules).
- Re-check links when revisiting; claim a task in its issue per
  [CONTRIBUTING](../../CONTRIBUTING.md) before writing, so nobody duplicates work.

## Sources

Retrieved 2026-12-19. Method precedent, practice pages, and upstream's own measured records.

1. Upstream at `52c0b482`: [t2-c latprobe plan](../wip/train-plan/t2-c-latprobe.md) (planned camera
   stand, stage 4, not run at the baseline; 4.2 ms resolution; negative-control idea, the ≤~30 ms panel **estimate**),
   [tools/latprobe](../../tools/latprobe/latprobe.py) (14-cell marker strip, DwmFlush ±1
   composition), [STATUS.md](../STATUS.md) + [releases/1.6.4.md](../releases/1.6.4.md) (100 fps
   camera runs), [wip/train-gui/g8.md](../wip/train-gui/g8.md) (Integra numbers),
   [tools/integra-measure/measure.py](../../tools/integra-measure/measure.py) (boundary discipline),
   [warnings.md](../warnings.md) — EV-C / EV-V / EV-H as marked.
2. [Gear Geeks — How to measure your own input latency](https://geargeeksgaming.com/latency/measuring-latency)
   (2026-09-01) — EV-R.
3. [ScreenTest — input lag test](https://screentest.dev/input-lag-test) — EV-R.
4. [Tembrica — camera lag test](https://tembrica.com/en/camera-lag-test) (2026-10-30) — EV-R.
5. [Toolkit Gen — slow-mo latency meter](https://toolkitgen.com/tool/slowmo_latency_meter) and its
   [guide](https://toolkitgen.com/guide/slowmo-video-input-lag-testing-guide) (2026-11-20) — EV-R;
   used including as a labelled example of over-claiming what averaging buys.
6. [Galaxy of Tools](https://galaxyoftools.com/input-lag-test), [ScreenCheckPro](https://screencheckpro.com/input-lag-test),
   [OnlineHardwareTest](https://onlinehardwaretest.com/input-lag-test) — EV-R (frame-count arithmetic;
   the browser-cannot-see-the-panel boundary; LDAT/Bodnar context).
7. [SLATE — googleinterns/screen-latency-testing](https://github.com/googleinterns/screen-latency-testing)
   (Apache-2.0; HEAD `da1029c8`, retrieved 2026-12-19) — EV-T. (The repository is published under
   the longer name; the short-name URL 404s at retrieval time.)
8. Dossena et al., [OpenLDAT — A system for the measurement of display latency metrics](https://doi.org/10.1002/jsid.1104),
   *Journal of the Society for Information Display*, 2022, DOI 10.1002/jsid.1104 — EV-D.
