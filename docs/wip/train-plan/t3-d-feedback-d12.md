# Lane t3-d-feedback, stage d1.2: `timeline.py` and the foreground sampler

Branch `t3-d-feedback-d12` (worktree `C:/dev/ggl-wt/t3-d12`), cut from the lane at `bc0724f`. Lane file:
`docs/wip/train-plan/t3-d-feedback.md` (stage d1, deviation 3, ADV-19 B2, lead decision 4). Stage d1 is cut in
three: d1.1 `orchestrator/feedback.py` (other worker, `C:/dev/ggl-wt/t3-d`), d1.2 here, d1.3 launcher wiring.

## Status

- [x] 1. `eyepiece-pc/timeline.py` + `tests/test_timeline.py` (11 passed; NEG OK against bc0724f, module absent),
  corpus `tests/data/feedback/timeline-run.txt`, `timeline-360.txt` (synthetic excerpts of the 2026-12-04 logs
  `live76b`, `live360w`; no user name, no serial). Ruff clean. Checked by hand on two real logs (b2: one capture
  restart found; p1: five web360 events).
- [ ] 2. `orchestrator/foreground.py` + `tests/test_foreground_sampler.py`

## Contract for d1.1 and d1.3

### timeline (`eyepiece-pc/timeline.py`, `import timeline`; only `re` imported, no I/O)

- `timeline.build(lines, period_s=timeline.LOGGED_PERIOD_S) -> dict`. `lines`: iterable of str (bytes are decoded,
  other types skipped) or one str. Never raises.
- Returns `{'intervals': [row], 'events': [event], 'summary': summary, 'skipped': int}`.
  - row (one per stats line): `i, t_s, avg_fps, mbit, keys, late_dropped, shown, dropped, decode_us, send_fps,
    lat_p50_ms, lat_p95_ms, shown_fps, paused (str 'False'|'True'|'health'|'idle'), health (str|None),
    player360 (None|'playing'|'paused'|'end'), shown_growth (int), counter_reset (bool)`.
  - event: `{'i': index of the next stats row, 't_s': float, 'kind': str, 'text': str (<=160 chars)}`; kinds:
    `picture_stopped, retry, picture_back, capture_restart, capture_ended, step, restart, encoder_next,
    session360_stopped, picture_confirmed, connection, web360, mark ('user mark HH:MM:SS'), pause, resume,
    player360`.
  - summary: `stats_lines, period_s, duration_s, send_fps_mean, send_fps_min, shown_growth_total, dropped_last,
    late_dropped_last, restarts (restart + capture_restart), picture_stopped, picture_back, pauses, marks,
    longest_no_shown_s, longest_no_shown_at_s (None if none), events_by_kind {kind: n}`.
- `timeline.render(tl, max_rows=120) -> str`: first line `picture timeline: ...`, then rows and events in order;
  over `max_rows` the middle rows are cut (`  ...`), rows next to an event stay.
- `timeline.parse_stats(line) -> dict | None` (the row fields above without `i, t_s, shown_growth, counter_reset`).
- Facts d1.3 must know: run log lines have no clock; the launcher's `on_stats` logs only one stats line in ten
  (`state['n'] % 10 == 1`), so `t_s` is approximate (30 s per logged line, `period_s=3.0` for the full stream).
  The same rule also drops 9 of 10 EVENT lines that come through `on_stats` (`picture stopped:`, restarts,
  step-downs): request for d1.3: log every `on_stats` line that does not contain `fps avg`, else the timeline
  misses them. Event text is raw log text (the 360 file name is dropped); the bundle sanitises the rendered text
  like any log text. Once the launcher imports `timeline`/`foreground`, `packaging/ShramkoGogglesLink-Setup.spec`
  hiddenimports need them (`tests/test_spec_hiddenimports.py`).

### sampler (`orchestrator/foreground.py`)

(written with part 2)

## Cost notes
