"""1.8.0 B-001, lead's decision: after a stream the goggles may stay on their home screen (their stock USB mode) and
reach_service_mode re-sent the service-mode command (0x64) every ~2 s for ever. In stream_rounds the reach of a round
after a stream now ends after deploy_goggles3.REACH_AGAIN_S; that round counts as a short connection (report code
service_mode_timeout, never -1001), with the same pauses, limit and Try again dialog. The first start and every other
caller wait as before. review-39 F1 (when the clock runs, the stop round, the words): tests/test_reconnect_clock_180.py.
Fakes only (the rig of test_screen_held / test_link_drops): no goggles, no adb, no USB."""
import types

import pytest

import deploy_goggles3
import shramko_goggles_link as sl
from test_link_drops import counted  # noqa: F401 - the fixture
from test_screen_held import Enough, rig  # noqa: F401 - the fixture


@pytest.fixture
def rounds(counted, monkeypatch):  # noqa: F811
    """counted(...) on our own clock; `reach(first)` is the fake service-mode step. Ends advance the same clock."""
    clock, pauses, reaches = [5000.0], [], []

    def sleep(s):
        pauses.append(s)
        clock[0] += s

    def go(*ends, reach):
        monkeypatch.setattr(sl, 'time', types.SimpleNamespace(monotonic=lambda: clock[0], sleep=sleep))

        def step(adb, first=False):
            t0 = clock[0]
            try:
                reach(first, clock)
            finally:
                reaches.append((first, clock[0] - t0, getattr(sl, 'REACH_DEADLINE', {}).get('at')))
        monkeypatch.setattr(sl, 'reach_service_mode', step)
        r = counted(*[(lambda s: lambda args, _c: clock.__setitem__(0, clock[0] + s))(s) for s in ends])
        r.pauses, r.reaches = pauses, reaches
        return r
    return go


def home_screen(first, clock):
    """The first reach finds the goggles; every later one meets goggles on their home screen: 0x64 every 2 s, ADB
    never holds (reach_service_mode's clock before each command; the real one: tests/test_reconnect_clock_180.py)."""
    if first:
        return
    while True:
        sl.reach_clock(True)
        clock[0] += 2


def test_after_a_stream_the_reach_ends_and_each_one_counts_up_to_the_stop(rounds):
    r = rounds(15, reach=home_screen)
    # review-39 F1: the stop names what happened (not "kept ending soon after the start") and no cable hint
    assert isinstance(r.end, sl.Fatal) and str(r.end) == sl.SERVICE_MODE_STOP_TEXT % deploy_goggles3.REACH_AGAIN_S
    assert r.deploys == 1                               # no install after the stream: the goggles never came back
    took = [d for first, d, _ in r.reaches if not first]
    assert len(took) == 4 and all(deploy_goggles3.REACH_AGAIN_S <= d < deploy_goggles3.REACH_AGAIN_S + 2 for d in took)
    assert r.pauses == [3, 10, 20, 30]
    assert sl.SERVICE_MODE_TIMEOUT_LINE % deploy_goggles3.REACH_AGAIN_S in r.said
    assert sl.LINK_DROP_HINT not in r.said


def test_the_report_names_the_timeout_not_the_receivers_code(rounds):
    rounds(15, reach=home_screen)
    assert sl.reconnect_facts() == {'reconnects': 4, 'reconnectsInRow': 5,
                                    'reconnectLastCode': 'service_mode_timeout'}
    assert sl.SERVICE_MODE_TIMEOUT_CODE == 'service_mode_timeout' != '-1001'


def test_the_end_is_the_same_try_again_dialog_with_its_own_words(rounds):
    from gui import stream as gs
    r = rounds(15, reach=home_screen)
    assert gs.end_extra(types.SimpleNamespace(end_code=None), str(r.end)) == {'code': gs.SERVICE_MODE_LIMIT_CODE}


def test_the_first_start_waits_as_before(rounds):
    def slow_first(first, clock):
        if first:                                       # the first reach: no deadline, a long wait still ends well
            for _ in range(300):
                assert getattr(sl, 'REACH_DEADLINE', {}).get('at') is None
                clock[0] += 2
    r = rounds(reach=slow_first)
    assert isinstance(r.end, Enough) and r.deploys == 1 and r.reaches[0][1] == 600


def test_the_deadline_never_outlives_the_reconnect(rounds):
    rounds(15, reach=home_screen)
    assert sl.REACH_DEADLINE['at'] is None and sl.REACH_DEADLINE['s'] is None


def test_the_limit_is_three_clean_stop_waits():
    assert deploy_goggles3.REACH_AGAIN_S == 3 * deploy_goggles3.WD_FINISH_S == 90
