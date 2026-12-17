"""1.7.1 analog lane, review 7m (code review + goggles-safety adversary on 440fe12..7309fe2, lead decisions D7-D12).

Failing tests written by the reviewer: each one fails on 7309fe2 and names the decision it holds the code to.
No goggles, no adb, no network: the stage-5 World of tests/test_analog_read.py.
"""
from gui import analog as an
from gui import analog_channel as ch
from orchestrator import tg_coexist
from test_analog_facts_1412b import _remove
from test_analog_keep_per_goggles import A, _keep_on_a


def test_d8_a_known_key_remove_that_may_leave_the_analog_in_memory_sets_the_power_cycle_fact_of_those_goggles(
        tmp_path):
    # D8: "Such a Remove sets the power_cycle fact (never try_up) under its own key when the analog may still be in
    # memory." Under a known bus key the code clears the facts on stock_now alone, so a Keep install removed while tgd
    # still runs opens the PC screen at once (and the deploy's coexist gate returns 'today' once /vendor/tinkerglass
    # is gone, deploy_goggles3.py:1280)
    w = _keep_on_a(tmp_path)
    w.api.check()
    _remove(w, stock_now=True, needs_power_cycle=True)      # restored; files gone, the analog may still be in memory
    assert w.api._saved.get('try_up') is not True
    assert an.bus_key(A) in (w.api._saved.get(an.POWER_CYCLE_FACTS) or [])
    assert w.api.pc_screen_gate(A) == 'power_cycle'
    assert an.keep_gate(w.api._saved, A) == 'power_cycle'     # the no-panel path (console, restart) too


def test_d11_every_goggles_link_file_in_data_local_tmp_is_refused():
    # D11: "refuse any declared write whose file name is one of Goggles Link's own files". OUR_TMP_FILES is not all of
    # them: the coexist marker (tg_coexist.MARKER, read by decide()) and the bridge binary the launcher pushes and runs
    # as root (shramko_goggles_link.py: adb.push(bridge, '/data/local/tmp/eyepiece_bridge')) are ours too
    assert tg_coexist.MARKER.startswith(ch.GGL_TMP + '/')
    assert ch.write_allowed(tg_coexist.MARKER) is False
    assert ch.write_allowed('/data/local/tmp/eyepiece_bridge') is False
    assert ch.write_allowed('/data/local/tmp/some_analog_file') is True      # the folder itself stays allowed

