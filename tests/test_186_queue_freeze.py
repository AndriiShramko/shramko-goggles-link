"""Lane 186-queue-freeze: the sender's own queue took pictures that arrive together for a backlog, dropped one, and the
goggles stood still up to the next key picture (0.2-0.9 s). On Goggles 3 and up to 75 pictures a second such a burst may now
go out, within a budget of late pictures; everywhere else the rule is 1.8.5's. Replay on recorded and made-up arrival
times (tests/u186_replay.py, tests/u186_search.py); no ffmpeg, no goggles."""
import re
import socket
import sys
import threading
import time
from types import SimpleNamespace

import pytest

import deadman
import eyepiece_pc as e
import shramko_goggles_link as launcher
import timeline
import u186_replay as replay
import u186_search as search
from gui import stream

RUNS = replay.recorded()
REFRESH = 1e3 / replay.PANEL_HZ


# ---- replay: from the read on this PC to the refresh of the goggles' panel -----------------------------------------------

@pytest.mark.parametrize('run', sorted(RUNS))
@pytest.mark.parametrize('together', [4, 5, 8])
def test_a_recorded_gap_is_no_longer_than_the_hole_in_the_capture(run, together):
    freeze, oldest, normal = replay.recorded_gap(e, run, RUNS[run], together)
    assert freeze <= together * 1000 / 60 + 2 * REFRESH + 5, 'the hole itself and one picture, not up to the next key'
    assert oldest <= (55 if together < 8 else 85) and normal <= 150


@pytest.mark.parametrize('hole, together', replay.HOLES + ((0.064, 8), (0.250, 4)))
def test_a_burst_at_60_fps_does_not_freeze_the_picture_and_is_worked_off(hole, together):
    for freeze, oldest, normal in replay.bursts(e, 60, hole, together):
        assert freeze <= hole * 1e3 + 2 * REFRESH + 5
        assert oldest <= 85 and normal <= 200


def _median(shown, a, b):
    ages = sorted((t - read) * 1e3 for t, read in shown if a <= t < b)
    return ages[len(ages) // 2]


def _freeze(shown, a, b):
    return max(y[0] - x[0] for x, y in zip(shown, shown[1:]) if a <= y[0] < b) * 1e3


def test_the_budget_is_saved_up_while_the_stream_runs_and_used_up_by_bursts():
    """2 % of the pictures may be late: nothing right after the start, a burst of 6 after half a minute, not two a second."""
    rows = replay.holes_a_minute(60, 55, 0, 0)
    for at in [3.3] + [40.3 + 0.5 * k for k in range(20)]:
        rows = replay.with_hole(rows, at, 0.100, 6)
    shown, _q = replay.replay(e, rows, 60)
    assert _freeze(shown, 3, 5) > 300                      # up to the next key, as in 1.8.5
    assert _freeze(shown, 40, 42) <= 100 + 2 * REFRESH + 5
    assert _freeze(shown, 46, 52) > 300


HOLES_100 = [(43, 0.025), (43, 0.030), (120, 0.028), (193, 0.026), (43, 0.064), (193, 0.064)]     # the delta review's D1


@pytest.mark.parametrize('fps', [76, 90, 100, 120])
@pytest.mark.parametrize('per_minute, hole', HOLES_100)
def test_above_75_fps_the_rule_is_the_one_of_1_8_5(fps, per_minute, hole):
    """Without the panel's count the queue runs 1.8.5's expression (tests/test_182_b006_ab_fixes.py is its test)."""
    rows = replay.holes_a_minute(fps, 60, per_minute, hole)
    (a, q), (b, old) = (replay.replay(e, rows, fps, model=model, calm=30.0 * model) for model in (True, False))
    assert a == b and (q.late_dropped, q.chain_dropped) == (old.late_dropped, old.chain_dropped)


def test_75_fps_still_has_the_new_rule():
    rows = replay.with_hole(replay.holes_a_minute(75, 45, 0, 0), 40.3, 0.080, 6)
    assert _freeze(replay.replay(e, rows, 75)[0], 40, 43) <= 80 + 2 * REFRESH + 5
    assert _freeze(replay.replay(e, rows, 75, model=False)[0], 40, 43) > 300


def _against_1_8_5(p):
    rows = replay.holes_a_minute(p['fps'], 60, p['per'], p['hole'], seed=p['seed'], jitter=p['jitter'], wobble=p['wobble'])
    return [replay.summary(replay.replay(e, rows, p['fps'], link=search.link(p), model=model)[0], 60) for model in (False, True)]


def test_no_pattern_is_worse_than_1_8_5():
    """The lead's rule, on a small part of tests/u186_search.py: not over 1 s a minute more still, p95 not over 5 ms higher
    unless it stays under 35 ms."""
    runs = [(p, _against_1_8_5(p)) for p in (search.pattern(seed, 60) for seed in range(1, 81))]
    assert [(p, o, n) for p, (o, n) in runs if any(search.worse(o, n))] == []


@pytest.mark.parametrize('per_minute, share', [(10, 0.2), (43, 0.75), (193, 0.98)])
def test_holes_of_20_to_100_ms_stand_still_for_less_time(per_minute, share):
    runs = [_against_1_8_5(p) for p in search.grid() if (p['fps'], p['per'], p['seed']) == (60, per_minute, 1)]
    assert not any(any(search.worse(o, n)) for o, n in runs)
    assert sum(n[3] for _o, n in runs) <= share * sum(o[3] for o, _n in runs)


# ---- the display queue in the goggles --------------------------------------------------------------------------------

def _line(waiting, pushed=600):
    return 'dispout: pushed %d, returned %d, reclaimed (display drops) 0, errors 0' % (pushed, pushed - 2 - waiting)


def test_the_count_ends_at_the_places_the_display_queue_has():
    """The goggles refuse a picture that finds no place: it is never shown and adds no delay."""
    lead = e.PanelLead()
    for _ in range(e.BURST_MAX):
        lead.sent(1.0)
    assert e.PANEL_QUEUE <= lead.ahead(1.0) < e.PANEL_QUEUE + 1.01


def test_lines_that_fall_into_bursts_teach_no_rate():
    """The delta review's D2: the depths of a real run at 60 a second. Two such lines were taken for a panel of 60 Hz."""
    lead = e.PanelLead()
    for k, depth in enumerate((4, 4, 2, 4, 3)):
        lead.report(_line(depth - 2), 10.0 * k)
        lead.sent(10.0 * k)
        assert (lead.hz, lead.hold, lead.payback) == (e.PANEL_HZ, 0, False)
        assert lead.ahead(10.0 * k + 0.1) == 0


@pytest.mark.parametrize('hole', [0.050, 0.064])
def test_holes_and_held_bytes_for_twenty_minutes_do_not_end_in_a_freeze(hole):
    """D2 as a whole: 43 holes and 43 times bytes held for 70 ms a minute, a panel at its 100 Hz."""
    rows = replay.holes_a_minute(60, 1200, 43, hole, seed=2)
    held = search.Stands(43, 0.07, 0.07, 1200, 3, held=True)
    shown, q = replay.replay(e, rows, 60, link=held)
    old = replay.summary(replay.replay(e, rows, 60, link=search.Stands(43, 0.07, 0.07, 1200, 3, held=True), model=False)[0], 1200)
    new = replay.summary(shown, 1200)
    assert q.panel.hz == e.PANEL_HZ and new[3] <= old[3] and new[1] <= old[1] + 5
    for a in range(0, 1200, 300):
        assert sum(y[0] - x[0] for x, y in zip(shown, shown[1:]) if y[0] - x[0] > 0.1 and a <= y[0] < a + 300) / 5 <= 12


def test_a_burst_that_stays_in_the_goggles_is_made_up_for_and_the_rule_is_1_8_5_for_a_while():
    lead, at = e.PanelLead(), [0.0]

    def line(waiting, owed=False):
        at[0] += 10.0
        lead.owed = lead.owed or owed
        lead.report(_line(waiting), at[0])
        lead.sent(at[0])
        was, lead.payback = lead.payback, False
        return was, lead.hold
    assert line(5) == (False, 0)                            # no burst of ours: nothing to make up for
    assert line(2, owed=True) == (False, 0)                 # two wait: not a burst that stays
    assert line(5, owed=True) == (True, e.PANEL_HOLD)
    assert [line(0)[1] for _ in range(e.PANEL_HOLD)] == list(range(e.PANEL_HOLD - 1, -1, -1))
    assert line(5, owed=True) == (True, 2 * e.PANEL_HOLD)   # again: twice as long
    while lead.hold:
        line(0)
    assert line(0, owed=True) == (False, 0)                 # gone this time: the panel drains
    assert line(5, owed=True) == (True, e.PANEL_HOLD)


def test_the_drop_that_makes_up_for_a_burst_is_no_key_picture():
    q = _queue(3)
    q.items[0] = (0, True, 1.0)
    q.panel.payback = True
    assert q.pick(1.001) == (0, True) and q.panel.payback
    assert q.pick(1.002) is None and q.dropped == 2 and not q.panel.payback


def test_a_line_with_more_waiting_puts_the_count_right():
    lead = e.PanelLead()
    lead.report(_line(5), 10.0)
    lead.sent(10.0)
    assert lead.ahead(10.0) == pytest.approx(6)
    lead.report(_line(3), 20.0)                             # judged at the time it came, 40 ms ago
    lead.sent(20.04)
    assert lead.ahead(20.04) == pytest.approx(1, abs=0.01)


def test_a_panel_set_to_60_hz_gets_rid_of_the_burst_and_then_the_rule_of_1_8_5():
    rows = replay.holes_a_minute(60, 110, 0, 0)
    for at in (40.3, 90.3):
        rows = replay.with_hole(rows, at, 0.100, 6)
    shown, q = replay.replay(e, rows, 60, hz=60.0)
    calm = _median(shown, 20, 40)
    assert _freeze(shown, 40.3, 41) <= 100 + 3 * 1000 / 60 and _median(shown, 41, 48) >= calm + 50      # it does stay there
    assert _median(shown, 53, 60) <= calm + 5                        # one line of the receiver later it is gone
    assert _freeze(shown, 90.3, 92) > 300 and _median(shown, 92, 100) <= calm + 5
    assert q.panel.next_hold == 2 * e.PANEL_HOLD


def test_a_stream_faster_than_the_panel_is_not_cut_for_it():
    rows = replay.holes_a_minute(120, 30, 0, 0)             # --fps 120: the display refuses the surplus itself
    shown, q = replay.replay(e, rows, 120)
    assert q.dropped == 0 and replay.summary(shown, 30)[4] <= 40


@pytest.mark.parametrize('fps', [60, 100])
@pytest.mark.parametrize('length', replay.STALLS)
def test_a_link_that_stood_still_is_cut_and_back_to_normal_at_the_next_key(fps, length):
    for phase, (freeze, _oldest, normal) in zip(replay.PHASES, replay.stalls(e, fps, length)):
        to_key = (1.0 - (phase + 1.0 + length) % 1.0) * 1e3            # from the stall's end to the next key picture
        assert normal <= to_key + 40 and freeze <= length * 1e3 + to_key + 40
    rows = replay.steady(fps, 3.5 + length, 0.5)
    shown, q = replay.replay(e, rows, fps, stall=(1.0, 1.0 + length))
    assert q.late_dropped and q.dropped >= 0.5 * length * fps                 # cut, not sent late
    assert q.longest_wait <= e.CATCH_UP_AGE_S


def test_a_stall_of_60_ms_is_caught_up_without_a_freeze():
    for freeze, _oldest, normal in replay.stalls(e, 60, 0.06):
        assert freeze <= 100 and normal <= 200


@pytest.mark.parametrize('fps', [60, 100])
@pytest.mark.parametrize('load', [0.9, 1.0, 1.1])
def test_a_slow_link_builds_no_standing_queue(fps, load):
    """After a 60 ms stall the link takes one picture per `load` periods: with 1.0 and more the queue cannot drain, and
    the wait it has then would stay for good."""
    rows = [(t, 1000, key) for t, _size, key in replay.steady(fps, 8.0, 0.5)]
    shown, q = replay.replay(e, rows, fps, stall=(1.0, 1.06), send_s=lambda t, _n: load / fps if t >= 1.0 else 0.001)
    panel = replay.DECODE_S + 1.1 / replay.PANEL_HZ                # decoded, then at most one refresh and the picture before
    late = [k for k, (t, read) in enumerate(shown) if t > 1.07 and t - read > (2 + load) / fps + panel]
    # the picture in the write that stood still and one more; later one per cut at most, never two in a row
    assert len([k for k in late if shown[k][0] < 1.3]) <= 2
    later = [k for k in late if shown[k][0] >= 1.3]
    assert not any(b - a == 1 for a, b in zip(later, later[1:]))
    assert max(t - read for t, read in shown if t > 1.3) <= (2 + 2 * load) / fps + panel
    assert q.longest_wait <= e.CATCH_UP_AGE_S


# ---- the rule ----------------------------------------------------------------------------------------------------

def _fresh(fps=60, ahead=0.0, budget=60.0):
    """A queue for Goggles 3 with a full budget, whose panel still has `ahead` pictures to show at 1.0 s."""
    q = e.FreshQueue(fps, 1, clock=lambda: 0.0)
    q.panel, q.late_left = e.PanelLead(), budget
    q.panel.free = 1.0 + ahead / q.panel.hz
    return q


def _queue(n, t=1.0, fps=60, key_last=False, **kw):
    q = _fresh(fps, **kw)
    for k in range(n):
        q.put(k, key_last and k == n - 1, t=t)
    return q


def test_what_1_8_5_lets_out_goes_out_whatever_the_budget_says():
    q = _queue(3, ahead=6, budget=-60.0)
    assert [q.pick(1.001 + k * 0.002) for k in range(3)] == [(k, False) for k in range(3)] and q.dropped == 0


def test_a_key_picture_waiting_behind_takes_the_place_of_the_late_ones():
    q = _queue(4, key_last=True)
    assert q.pick(1.001) == (3, True) and q.dropped == 3


def test_a_burst_goes_out_only_when_the_budget_holds_all_its_late_pictures():
    """6 at once at 60 a second: 3 of them wait for over 2.6 refreshes, and 4.3 more until the panel has caught up."""
    q = _queue(6, budget=7.2)
    assert q.pick(1.001) is None and q.dropped == 6
    q = _queue(6, budget=7.5)
    assert [q.pick(1.001 + k * 0.0005) for k in range(6)] == [(k, False) for k in range(6)]
    assert 0 <= q.late_left < 0.3                          # paid once, not once for every picture
    q = _queue(6, budget=7.5, ahead=2)                     # with 2 still to show it is more
    assert q.pick(1.001) is None


def test_late_pictures_nobody_paid_for_are_taken_off_too():
    """The write stood still for 50 ms: that picture was late, although the queue let it out as fresh."""
    q = _fresh(budget=10.0)
    q.put('K', True, t=1.0)
    assert q.pick(1.001) == ('K', True) and q.pick(1.051) is None
    assert q.late_left == pytest.approx(9.0 + e.LATE_SHARE)
    q = _fresh(budget=10.0)
    q.put('K', True, t=1.0)
    assert q.pick(1.001) == ('K', True) and q.pick(1.002) is None
    assert q.late_left == pytest.approx(10.0 + e.LATE_SHARE)
    q = _fresh(budget=-60.0)                               # one key period of debt at most
    q.put('K', True, t=1.0)
    assert q.pick(1.001) == ('K', True) and q.pick(1.051) is None and q.late_left == -60.0
    q = _fresh(budget=60.0)                                # and in store
    q.put('K', True, t=1.0)
    assert q.pick(1.001) == ('K', True) and q.pick(1.002) is None and q.late_left == 60.0


def test_twelve_waiting_go_out_thirteen_are_more_than_the_goggles_hold():
    q = _queue(12)
    assert [q.pick(1.001 + k * 0.002) for k in range(12)] == [(k, False) for k in range(12)]
    assert q.dropped == 0
    q = _queue(13)
    assert q.pick(1.001) is None and q.dropped == 13
    assert e.BURST_MAX <= replay.RECV_CAP - 4


def test_a_late_queue_gets_one_catch_up_time_only():
    q = _fresh()
    for k in range(10):
        q.put(k, False, t=1.0 + k * 0.001)
    for k in range(7):                                     # 40 ms waited, over 2 periods: the catch-up begins, 8 ms a send
        assert q.pick(1.040 + k * 0.008) == (k, False)
    assert q.pick(1.096) is None and q.need_idr            # 56 ms later and still over: a standing queue
    assert (q.late_dropped + q.chain_dropped, q.items) == (3, [])
    q.put('K', True, t=1.099)
    assert q.pick(1.100) == ('K', True)
    for k in range(3):
        q.put(k, False, t=1.101)
    for k in range(3):                                     # the queue had been empty: a new catch-up time
        assert q.pick(1.140 + k * 0.002) == (k, False)


def test_a_fresh_picture_ends_the_catch_up_time():
    q = _fresh()
    q.put(0, False, t=1.0)
    q.put(1, False, t=1.03)
    assert q.pick(1.040) == (0, False) and q.pick(1.041) == (1, False)
    for k in (2, 3):
        q.put(k, False, t=1.101)
    assert q.pick(1.140) == (2, False)                     # 100 ms after the first late one


def test_a_picture_nothing_refers_to_is_left_out_as_before():
    q = _fresh()
    for k in range(4):
        q.put(k, False, t=1.0, disposable=True)
    assert q.pick(1.001) == (2, False) and q.dropped == 2 and not q.need_idr      # 2 periods without the 3 ms


def test_a_link_hardly_faster_than_the_pictures_is_cut_after_one_late_picture():
    q = _queue(4)
    assert q.pick(1.040) == (0, False)
    assert q.pick(1.049) is None and q.need_idr            # that send took 9 ms, over half a period: it hardly drains


def test_older_than_the_limit_is_cut_the_last_one_alone_goes():
    q = _queue(3)
    assert q.pick(1.101) is None and q.late_dropped == 3
    q = _queue(1)
    assert q.pick(1.300) == (0, False)                     # nothing newer: dropping it would only freeze the picture


def test_capture_times_keep_the_old_limit():
    # --framing flv: the age comes from the capture, so it is not a wait in this queue that could drain
    q = _queue(2)
    q.by_capture = True
    assert q.pick(1.035) is None and q.late_dropped == 2


def test_the_native_helper_is_unchanged():
    q = e.FreshQueue(60, 1, clock=lambda: 0.0)
    asked = []
    q.on_need_idr = lambda: asked.append(1)
    for k in range(3):
        q.put(k, False, t=1.0)
    assert q.pick(1.0005) is None and asked == [1] and q.late_dropped == 1


S4 = b'\x00\x00\x00\x01'


def test_eight_pictures_in_one_read_of_the_pipe_reach_the_sender():
    def au(key):
        head = b'\x67\x64\x00\x28\xac\xd9\x40\x78' + S4 + b'\x68\xeb\xe3\xcb' + S4 + b'\x65' if key else b'\x41'
        return S4 + b'\x09\xf0' + S4 + head + b'\x88' * 200
    chunks = [b''.join([au(True)] + [au(False)] * 7)]
    stats = dict(filler_bytes=0, flow_counters=e.FlowCounters())
    q = e.FreshQueue(60, 1)
    q.panel, q.late_left = e.PanelLead(), 60.0
    reader = threading.Thread(target=e.encoder_reader, args=(
        type('Out', (), {'read': lambda self, _n: chunks.pop(0) if chunks else b''})(), q, e.PileUpGuard(), stats,
        e.PtsClock()))
    reader.start()
    reader.join(5)
    got = []
    while True:
        item = q.get(0.5)
        if item is e.FreshQueue.END:
            break
        assert item is not None
        got.append(item[1])
    assert got == [True] + [False] * 7 and q.dropped == 0
    assert stats['flow_counters'].waits()[1] == 8


# ---- the log -----------------------------------------------------------------------------------------------------

def _gap(away):
    q = e.FreshQueue(60, 1, clock=lambda: 0.0)
    q.put('K', True, t=1.0)
    assert q.pick(1.001) == ('K', True)
    assert q.pick(1.001 + away) is None
    for k in range(13):
        q.put(k, False, t=1.064)
    assert q.pick(max(1.065, 1.001 + away)) is None
    q.put('K2', True, t=1.9)
    assert q.freeze is None                                # not before the key that ends it has gone
    assert q.pick(1.901) == ('K2', True)
    return q


def test_one_line_per_gap_with_what_the_queue_saw():
    q = _gap(0.002)
    line = e.freeze_line(q.freeze, 6.83)
    assert line == ("Low picture rate: picture frozen 900 ms at 6.8 s: the sender's queue dropped 13 pictures (10 late, "
                    "3 up to the key picture); 13 were waiting, 64 ms since the picture before, the send before took "
                    "2 ms.")
    q.freeze = None
    q.put('P', False, t=1.95)
    assert q.pick(1.951) == ('P', False) and q.freeze is None
    # always in the log, never progress for the watchdog, nothing new in the window
    logged = []
    assert launcher.flow_stats_line(line, {'n': 0}, lambda ln, mark=True: logged.append(ln)) and logged == [line]
    assert line.startswith(deadman.FLOW_LINES) and not deadman.ShownProgress()(line)
    assert not stream.LOW_RATE_LINE.search(line)


def test_the_line_says_where_the_rule_of_1_8_5_holds():
    for fps, said in ((100, True), (76, True), (75, False), (60, False)):
        q = _fresh(fps)
        q.put('K', True, t=1.0)
        assert q.pick(1.001) == ('K', True) and q.pick(1.002) is None
        for k in range(14):
            q.put(k, False, t=1.1)
        assert q.pick(1.101) is None
        q.put('K2', True, t=1.9)
        assert q.pick(1.901) == ('K2', True)
        assert (' Above 75 pictures a second the queue keeps the rule of 1.8.5.' in e.freeze_line(q.freeze, 1.0)) == said, fps


def test_a_wait_the_program_asked_for_is_no_gap():
    q = _gap(0.002)
    q.freeze = None
    for k in range(13):
        q.put(k, False, t=2.0)
    assert q.pick(2.001) is None and q.broke is not None
    q.wait_for_key(2.01, held=True)                        # a pause begins in the middle of it
    q.put('K', True, t=3.0)
    assert q.pick(3.001) == ('K', True) and q.freeze is None


def test_the_send_line_says_how_the_pictures_came_and_stays_readable():
    fc = e.FlowCounters()
    for t in (1.0, 1.0167, 1.0807, 1.0808, 1.0809, 1.081, 1.0977):
        fc.add(1000, False, t)
    note = e.wait_note(fc)
    assert note == ' | longest wait for a picture 64 ms, most at once 4 (last 30 s), waits over 50 ms 1'
    for _ in range(9):                                     # the log gets one send line in ten
        assert e.wait_note(fc) == note
    assert e.wait_note(fc) == ' | longest wait for a picture 0 ms, most at once 0 (last 30 s), waits over 50 ms 1'
    assert e.wait_note(None) == ''
    line = ('send  60.0 fps avg |  30.0 Mbit/s | keys 9 | late-dropped 0 | shown 99 dropped 4 decode 1234us | send->push '
            'p95 9 ms' + note + ' | send 59.9 fps | lat p50 4.0 p95 9.0 ms | shown 59.9 fps | paused False')
    st = timeline.parse_stats(line)
    assert (st['shown'], st['send_fps'], st['lat_p95_ms']) == (99, 59.9, 9.0)
    assert re.search(r'lat_line \+ wait_note\(', open(e.__file__, encoding='utf-8').read())


def _windows(rows, fps, send_s=None):
    """The replay's drops as the session's 3 s windows see them -> the low rate lines."""
    shown, q = replay.replay(e, rows, fps, send_s=send_s)
    fw, out = e.FlowWatch(clock=lambda: 100.0), []
    for i in (1, 2, 3):                                    # the run cut into three equal windows
        fc = e.FlowCounters()
        fc.add(1000, False)
        part = type('Q', (), {k: getattr(q, k) * i // 3 for k in ('late_dropped', 'chain_dropped', 'link_dropped')})
        out += fw.window(dict(flow_counters=fc, sent=(len(rows) - q.dropped) * i // 3, dropped=0), part, rows[-1][0] / 3, fps, 30)
    return [ln for ln in out if ln.startswith(e.LOW_RATE_PREFIX)]


@pytest.mark.parametrize('fps', [60, 100])
@pytest.mark.parametrize('load', [1.1, 1.3, 1.6, 1.9, 2.2])
def test_a_link_too_slow_for_the_stream_is_named_and_the_window_says_so(fps, load):
    lows = _windows(replay.holes_a_minute(fps, 30, 0, 0), fps, send_s=lambda _t, _n: load / fps)
    assert len(lows) == 1 and 'measured cause: link (' in lows[0]
    assert stream.LOW_RATE_LINE.search(lows[0])            # "Try another USB port or cable" in the window


def test_our_own_drops_over_a_good_link_are_not_blamed_on_it():
    lows = _windows(replay.holes_a_minute(100, 60, 193, 0.064), 100)
    assert len(lows) == 1 and "measured cause: queue (" in lows[0] and "dropped by the sender's own queue" in lows[0]
    assert not stream.LOW_RATE_LINE.search(lows[0])


def test_gap_lines_have_a_limit_a_minute_and_say_what_was_left_out():
    log, gap = e.GapLog(), _gap(0.002).freeze
    lines = [log.line(gap, 100.0 + k, 1.0) for k in range(20)]
    assert [bool(ln) for ln in lines] == [True] * e.GAP_LINES + [False] * (20 - e.GAP_LINES)
    line = log.line(gap, 160.5, 61.0)
    assert line.endswith(' %d more since the last such line, %.0f ms in all.' % (20 - e.GAP_LINES, 900 * (20 - e.GAP_LINES)))
    assert 'more since' not in log.line(gap, 161.5, 62.0)
    assert log.line(dict(gap, s=0.09), 300.0, 200.0) is None


def test_a_gap_that_ends_in_an_encoder_restart_is_one_gap():
    q = e.FreshQueue(60, 1, clock=lambda: 0.0)
    q.put('K', True, t=1.0)
    q.pick(1.001)
    for k in range(13):
        q.put(k, False, t=1.064)
    assert q.pick(1.065) is None
    new = e.FreshQueue(60, 1, clock=lambda: 0.0)
    new.broke = q.gap()
    new.put('K', True, t=3.5)
    assert new.pick(3.501) == ('K', True)
    f = new.freeze
    assert (round(f['s'], 3), f['late'], f['chain'], f['restarts']) == (2.5, 10, 3, 1)
    assert e.freeze_line(f, 2.0).endswith(' The encoder was restarted in it (1).')
    assert e.FreshQueue(60, 1).gap() is None


def _session(monkeypatch, gop, life_s, **more):
    from test_idr_wait_slow_capture import FAKE
    from test_resume_after_pause import DARK, Receiver
    # every picture but a key alone is a backlog. Not 0: before Python 3.13 the clock on Windows steps by 15.6 ms, and a
    # picture sent in the step it was read in is 0 s old
    monkeypatch.setattr(e, 'FRESH_PERIODS', -1)
    monkeypatch.setattr(e, 'BURST_MAX', 0)
    monkeypatch.setattr(e, 'encoder_command', lambda *a, **k: [sys.executable, FAKE, '60', '30' if a[2] == 50 else str(gop)])
    rx, lines = Receiver(life_s), []
    args = SimpleNamespace(source='desktop', mbit=40, display=0, keyframe_seconds=1, frames=0, host='127.0.0.1',
                           port=rx.port, headtrack=False, opentrack_port=0, blind_seconds=1e9, on_stats=lines.append,
                           on_goggles_log=lambda s: None, on_picture=lambda *a: None, pause_frame=DARK, **more)
    return e.session(args, 'ffmpeg', 'ddagrab', 'h264_nvenc', 60), args, [ln for ln in lines if 'picture frozen' in ln]


def test_the_session_counts_what_it_sends_and_takes_an_open_gap(monkeypatch):
    made = []

    class Lead(e.PanelLead):
        def __init__(self):
            super().__init__()
            self.n = 0
            made.append(self)

        def sent(self, now):
            self.n += 1
            super().sent(now)

    monkeypatch.setattr(e, 'PanelLead', Lead)
    q = e.FreshQueue(60, 1, clock=time.monotonic)
    now = time.monotonic() - 1     # a gap of 1 s: the first key of a quick encoder must not end it before 100 ms
    q.put('K', True, t=now)
    q.pick(now)
    for k in range(13):
        q.put(k, False, t=now + 0.06)
    assert q.pick(now + 0.06) is None
    _r, _args, lines = _session(monkeypatch, 30, 3.0, open_gap=q.gap())
    assert len(made) == 1 and made[0].n >= 4          # only the keys go, 2 a second
    assert ' The encoder was restarted in it (1).' in lines[0]


def test_a_line_of_the_receivers_log_reaches_the_count():
    import ep_protocol as ep
    text, got = b'dispout: pushed 600, returned 598, reclaimed (display drops) 0, errors 0', []
    ours, theirs = socket.socketpair()
    theirs.sendall(ep.header(ep.EP_LOG, len(text)) + text)
    theirs.close()
    lead = SimpleNamespace(report=lambda line, now: got.append((line, abs(now - time.monotonic()) < 1)))
    e._read_receiver(ours, dict(goggles_log=[], panel=lead), None, threading.Event(), lambda s: None)
    ours.close()
    assert got == [(text.decode(), True)] and e.DISPLAY_LINE.search(text.decode())


def test_the_session_writes_the_gap_line_and_hands_an_open_gap_on(monkeypatch):
    _r, args, lines = _session(monkeypatch, 30, 3.0)
    assert lines and all(ln.startswith(e.LOW_RATE_PREFIX) for ln in lines) and len(lines) <= e.GAP_LINES
    r, args, lines = _session(monkeypatch, 100000, 6.0)
    assert (r['reason'], r['err'][:11]) == ('restart', 'no keyframe') and not lines
    assert args.open_gap['restarts'] == 1 and args.open_gap['since'] > 0


def test_an_encoder_change_inside_the_session_hands_the_open_gap_on_too(monkeypatch):
    from test_step_down import FakePlan
    r, _args, lines = _session(monkeypatch, 100000, 6.0, plan=FakePlan(60, 30, after_s=0.0))      # the first one makes no more keys
    assert r.get('reason') != 'restart' and lines and ' The encoder was restarted in it (1).' in lines[0]


@pytest.mark.parametrize('theirs', [False, True])
def test_only_the_eyepiece_receiver_gets_the_count(monkeypatch, theirs):
    """Another receiver has another display queue: without the count the rule there is 1.8.5's."""
    made, real = [], e.FreshQueue

    def queue(*a, **k):
        made.append(real(*a, **k))
        return made[-1]
    monkeypatch.setattr(e, 'FreshQueue', queue)
    queue.END = real.END
    if theirs:
        other = SimpleNamespace(**{k: v for k, v in vars(e.ep).items() if not k.startswith('__')})
        connect = e.connect_goggles
        monkeypatch.setattr(e, 'connect_goggles', lambda args: (connect(args)[0], other))
    _session(monkeypatch, 30, 1.5)
    assert made and all((q.panel is None) == theirs for q in made)


def test_the_hold_tool_finds_only_our_own_ffmpeg(monkeypatch):
    """Of a source run and of the installed program; never another program's."""
    def proc(name, parent=None, cmdline=()):
        return SimpleNamespace(info=dict(name=name), name=lambda: name, parent=lambda: parent, cmdline=lambda: list(cmdline))
    ours = [proc('ffmpeg.exe', proc('python.exe', cmdline=['python', 'C:/x/shramko_goggles_link.py', '--cli'])),
            proc('ffmpeg.exe', proc('ShramkoGogglesLink-Setup-1.8.5.exe', cmdline=['C:/x/ShramkoGogglesLink-Setup-1.8.5.exe']))]
    others = [proc('ffmpeg.exe', proc('obs64.exe', cmdline=['obs64.exe'])), proc('ffmpeg.exe'),
              proc('ShramkoGogglesLink-Setup-1.8.5.exe')]
    monkeypatch.setitem(sys.modules, 'psutil', SimpleNamespace(process_iter=lambda fields: others + ours, Error=OSError))
    monkeypatch.delitem(sys.modules, 'u186_hold', raising=False)
    import u186_hold
    monkeypatch.delitem(sys.modules, 'u186_hold')            # not kept with the stand-in inside
    assert u186_hold.our_ffmpeg() == ours
