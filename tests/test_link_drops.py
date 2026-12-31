"""I1 (1.7.0, 10 reports): connections that end soon after their start. The program counts them, says once what to
try (the port, the cable, a power cycle) and after the 5th in a row stops at the start of the next round, after
reach_service_mode: ADB is up then, so main()'s stop_once reaches the goggles, and nothing is installed a 6th time.
Every setup step, service-mode command and lost connection gets a time in the run log. Fakes only (the rig of
tests/test_screen_held.py): no goggles, no adb."""
import types

import pytest

import shramko_goggles_link as sl
from test_screen_held import Adb, Enough, rig  # noqa: F401 - rig is the fixture


def lasting(seconds):
    def end(args, clock):
        clock[0] += seconds
    return end


@pytest.fixture
def counted(rig, monkeypatch):  # noqa: F811
    """rig(...) with the order of service-mode reaches and installs, and a fresh run clock for the stamps."""
    events = []
    monkeypatch.setattr(sl, 'RUN_SEEN', {'firmware': None}, raising=False)   # stage a's; absent in 1.6.9
    monkeypatch.setattr(sl, 'reach_service_mode', lambda adb, first=False: events.append('reach'))

    def go(*ends, **k):
        r = rig(*ends, install=lambda n: events.append('deploy'), **k)
        r.events = events
        return r
    return go


def test_five_short_connections_stop_after_the_sixth_reach_and_before_a_sixth_install(counted):
    r = counted(*[lasting(15)] * 7)
    assert isinstance(r.end, sl.Fatal) and str(r.end) == sl.LINK_DROP_TEXT % 5
    assert r.deploys == 5 and r.events.count('reach') == 6 and r.events[-1] == 'reach'
    assert r.adb.here and r.adb.find_goggles()       # the stop in main()'s finally finds the goggles over adb
    assert r.said.count(sl.LINK_DROP_HINT) == 1
    ended = [i for i, t in enumerate(r.said) if t.startswith('The connection to the goggles ended')]
    assert ended[1] < r.said.index(sl.LINK_DROP_HINT) < ended[2]                  # at the 2nd short one


def test_the_other_program_on_the_goggles_is_named_after_the_cable_hint(counted, monkeypatch):
    note = 'OpenG3 is installed on these goggles. ...'      # wtfosG3 has its own order: tests/test_b135_wtfos_link_lost.py
    monkeypatch.setattr(sl, 'MODS_SEEN', {'state': None, 'tries': 0, 'notes': ['of the run before']})

    def found(args, clock):                  # the look beside the picture found it (foreign_mods.now)
        sl.MODS_SEEN['notes'] = [note]
        clock[0] += 15
    r = counted(*[found] * 3)
    assert 'of the run before' not in r.said
    assert r.said[r.said.index(sl.LINK_DROP_HINT) + 1] == note and r.said.count(note) == 1


def test_long_connections_give_no_hint_and_no_stop(counted):
    r = counted(*[lasting(600)] * 7)
    assert isinstance(r.end, Enough) and r.deploys == 8 and sl.LINK_DROP_HINT not in r.said


def test_a_long_connection_starts_the_count_again(counted):
    r = counted(*[lasting(15)] * 4 + [lasting(600)] + [lasting(15)] * 4)
    assert isinstance(r.end, Enough) and r.deploys == 10
    assert r.said.count(sl.LINK_DROP_HINT) == 1


def test_one_more_short_connection_after_a_reset_does_not_stop(counted):
    r = counted(*[lasting(15)] * 4 + [lasting(121)] + [lasting(15)])
    assert isinstance(r.end, Enough) and r.deploys == 7


def test_the_words_name_what_to_try_not_a_cause():
    for t in (sl.LINK_DROP_HINT, sl.LINK_DROP_TEXT):
        assert 'USB port on the PC itself' in t and 'another USB-C cable' in t and 'off and on' in t
        assert 'because' not in t and 'fixed' not in t.lower()
    assert '(times in a row: 5)' in sl.LINK_DROP_TEXT % 5


def test_each_lost_connection_and_the_receiver_start_get_a_time(counted):
    r = counted(lasting(15), lasting(30))
    stamps = [t for t in r.logged if t.startswith('[t+')]
    assert '[t+0.0 s] receiver running' in stamps
    assert '[t+15.0 s] the connection ended after 15.0 s' in stamps
    assert '[t+45.0 s] the connection ended after 30.0 s' in stamps


def test_setup_steps_get_a_time_and_keep_their_line(monkeypatch):
    logged = []
    clock = [50.0]
    monkeypatch.setattr(sl, 'RUN_SEEN', {'firmware': None, 't0': 40.0}, raising=False)
    monkeypatch.setattr(sl, 'log_only', lambda text, mark=True: logged.append(text))
    monkeypatch.setattr(sl, 'time', types.SimpleNamespace(monotonic=lambda: clock[0]))
    log = sl.stamped(logged.append)
    log('[1/6] SELinux permissive...')
    log('      an earlier receiver still runs')
    assert logged == ['[t+10.0 s] [1/6] SELinux permissive', '[1/6] SELinux permissive...',
                      '      an earlier receiver still runs']


def test_a_stamp_never_raises(monkeypatch):
    monkeypatch.setattr(sl, 'time', types.SimpleNamespace())          # no clock at all
    sl.stamp('anything')
