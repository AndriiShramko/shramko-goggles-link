"""1.7.1 analog lane, stage 6c-1: the Keep fact is kept per goggles (lead decision after wave 2b; review 7d item 3).

The PC screen must never start on goggles the panel knows have Keep. One PC may see several Goggles 3, one at a time:
a check of OTHER goggles that reads not_installed must not clear the Keep of the first. Lead decision D2 (14.12): the
adb serial is shared by DJI goggles (deploy_goggles3 D9), so the fact is keyed by the sha256 of the UNIT serial inside
the Windows bus name (Goggles3-<SN>, e3t-<SN>; the serial itself is never written); it survives a restart and is read
also when the window has no panel (ACTIVE None). Goggles whose bus name is not known (the PC screen's Start without
--goggles) wait while any fact is set. Goggles A and B below report the SAME adb serial and differ only by bus name.
No goggles, no adb, no network: the stage-5 World of tests/test_analog_read.py.
"""
import json
from pathlib import Path

import pytest
import test_analog_read as trd
import test_analog_runner as tr
from gui import analog as an
from gui import analog_runner as ar
from test_gui_launcher_hook import real_launcher  # noqa: F401 - the fixture of the launcher's real main()

A = 'Goggles3-753XN9N702FSPF'          # trd.G3's bus name
B = 'Goggles3-0QZ7TEST0000B1'
UNITS = ('753XN9N702FSPF', '0QZ7TEST0000B1')


def nodes_of(bus):
    inst = 'USB\\VID_2CA3&PID_0020\\' + bus[-6:]
    return [trd.node(inst, bus), trd.node('USB\\VID_2CA3&PID_0020&MI_00\\7&' + bus[-6:], mi=0, parent=inst)]


def plug(w, bus):
    """Only the goggles with this bus name on USB now (both report the one shared adb serial)."""
    w.nodes = nodes_of(bus)


class SwitchAdb(trd.FakeAdb):
    """One Goggles 3 on USB at a time; `which` is the adb serial of the goggles plugged in now."""

    which = trd.SERIAL

    def find_goggles(self):
        self.calls.append(('find',))
        self.serial, self.transport = (self.which, self._t) if self.is_online else (None, None)
        return self.serial

    def devices(self):
        self.calls.append(('devices',))
        return [(self.which, 'device', 'transport_id:%s' % self._t)] if self.is_online else []


def _keep_on_a(tmp_path):
    w = trd.World(tmp_path, nodes=nodes_of(A), adb=SwitchAdb())
    w.api.check()
    assert w.api.install(consent=True)['ok']
    w.wait_state('installed')
    assert w.api.pc_screen_gate() == 'keep'
    return w


def _check_b_not_installed(w):
    plug(w, B)
    w.fp.state = 'not_installed'
    w.api.check()
    r = w.api._read
    assert r['ok'] and r['serial'] == trd.SERIAL and r['bus_key'] == an.bus_key(B) != an.bus_key(A)
    assert r['state'] == 'not_installed' and r['status_outcome'] == 'done', r


def test_two_goggles_a_check_of_b_never_clears_the_keep_of_a(tmp_path):
    w = _keep_on_a(tmp_path)
    _check_b_not_installed(w)
    assert w.api.pc_screen_gate() == 'keep'         # bus name not known + any Keep fact: refused
    assert w.api.pc_screen_gate(A) == 'keep'        # A still has Keep: refused
    assert w.api.pc_screen_gate(B) is None          # B read not_installed: no Keep on B
    plug(w, A)                                      # A again, still installed
    w.fp.state = 'on_at_power_on'
    w.api.check()
    assert w.api.pc_screen_gate(A) == 'keep'


def test_a_check_never_clears_a_keep_fact_only_a_restored_remove_does(tmp_path):
    # review 7e/7f, D2: a check that reads not_installed never clears a Keep fact (was: cleared, 6c-1)
    w = _keep_on_a(tmp_path)
    plug(w, B)                                      # B gets Keep too (a read of an installed state)
    w.fp.state = 'on_at_power_on'
    w.api.check()
    assert w.api.pc_screen_gate(B) == 'keep'
    plug(w, A)                                      # a check of A reads not_installed, stock now
    w.fp.state = 'not_installed'
    w.api.check()
    assert w.api._read['state'] == 'not_installed' and w.api._read['stock_now'] is True
    assert w.api.pc_screen_gate(A) == 'keep'
    assert w.api.pc_screen_gate(B) == 'keep' and w.api.pc_screen_gate() == 'keep'
    assert 'remove' in w.api.snapshot()['row']['actions']       # D2: the way out is offered on the stock row


def test_two_goggles_with_one_serial_a_check_of_the_second_never_clears_the_keep_of_the_first(tmp_path):
    w = _keep_on_a(tmp_path)                        # goggles 1: Keep installed, then unplugged
    plug(w, B)                                      # goggles 2 report the same adb serial (D9) and read stock
    w.fp.state = 'not_installed'
    w.api.check()
    assert w.api._read['ok'] and w.api._read['stock_now'] is True and w.api._read['serial'] == trd.SERIAL
    assert w.api.pc_screen_gate(A) == 'keep' and w.api.pc_screen_gate() == 'keep'


def test_a_power_cycle_fact_survives_a_restart_and_shows_its_own_text(tmp_path, monkeypatch):
    w = _keep_on_a(tmp_path)
    w.fp.script['remove'] = {'final': tr.final('remove', 'not_installed', stock_now=False, needs_power_cycle=True)}
    assert w.api.remove()['ok']
    w.wait_state('removed')
    assert w.api.pc_screen_gate(A) == 'power_cycle' and w.api.pc_screen_gate(B) is None
    base = Path(w.runner.base)
    text = (base / an.PANEL_STATE).read_text(encoding='utf-8')
    assert an.bus_key(A) in text and all(u not in text for u in UNITS) and A not in text
    monkeypatch.setattr(ar, 'default_base', lambda: base)
    monkeypatch.setattr(an, 'ACTIVE', None)         # the program restarted, no panel in this window
    assert an.pc_screen_gate() == 'power_cycle' and an.pc_screen_gate(A) == 'power_cycle'
    from gui import stream
    r = stream.Session(core=None).run_session('picture', [])
    assert r['ok'] is False and r['error']['code'] == 'analog_busy'
    assert r['error']['text'] == stream.ANALOG_POWER_CYCLE_TEXT
    assert 'switch' in stream.ANALOG_POWER_CYCLE_TEXT.lower() and 'Check my goggles' in stream.ANALOG_POWER_CYCLE_TEXT
    assert an.keep_gate({an.POWER_CYCLE_FACTS: 'x'}, B) == 'power_cycle'     # unreadable: every goggles wait
    assert stream._analog_gate(A) == 'power_cycle' and stream._analog_gate(B) is None   # D2: keyed by --goggles


def test_console_pc_screen_refuses_while_the_panel_gate_is_closed(real_launcher, tmp_path, monkeypatch):  # noqa: F811
    import shramko_goggles_link as sl
    rec, _seen = real_launcher
    monkeypatch.setattr(sl, 'window_default', lambda: False)
    monkeypatch.setattr(sl, 'cli_console', lambda: rec.append('cli_console'))
    monkeypatch.setattr(an, 'ACTIVE', None)         # the console has no panel: the facts come from the file
    monkeypatch.setattr(ar, 'default_base', lambda: tmp_path)

    def reached(adb, first=True, **kw):              # a launcher with no gate goes on to the goggles: end it here
        rec.append('service_mode')
        raise RuntimeError('reached service mode')

    monkeypatch.setattr(sl, 'reach_service_mode', reached)
    # 172 item 2 follow-up (lead 38): the console's Keep text names --pause-analog, no Remove (it was pinned here)
    for facts, words in (({an.KEEP_FACTS: [an.bus_key(A)]}, sl.PAUSE_ANALOG_FLAG),
                         ({an.POWER_CYCLE_FACTS: [an.bus_key(A)]}, 'Switch the goggles off and on')):
        (tmp_path / an.PANEL_STATE).write_text(json.dumps(facts), encoding='utf-8')
        for argv in (['--cli'], ['--cli', '--goggles', A]):     # D2: no --goggles = unknown key; A's own key
            # D12 (round-2 blocker): main() writes os.environ['SHRAMKO_GOGGLES'] for --goggles; through monkeypatch
            # it is undone after the test (test_device_profiles' picks run in the same process) and every run here
            # starts without the previous run's goggles
            monkeypatch.setenv('SHRAMKO_GOGGLES', '')
            del rec[:]
            with pytest.raises(sl.Fatal) as e:
                sl.main(argv)
            assert words in str(e.value) and 'Nothing was sent to the goggles' in str(e.value)
            assert 'cli_console' in rec
            assert rec.count('service_mode') == 0 and rec.count('deploy') == 0 and 'deadman_install' not in rec
        assert sl.analog_gate(B) is None and sl.analog_gate(A) is not None and sl.analog_gate() is not None


def test_keep_facts_survive_a_restart_and_never_hold_the_serial(tmp_path):
    w = _keep_on_a(tmp_path)
    _check_b_not_installed(w)
    again = trd.World(tmp_path, adb=SwitchAdb())    # the program restarted: the same data folder
    assert again.api.pc_screen_gate() == 'keep'
    assert again.api.pc_screen_gate(A) == 'keep'
    assert again.api.pc_screen_gate(B) is None
    text = (Path(w.runner.base) / an.PANEL_STATE).read_text(encoding='utf-8')
    assert an.bus_key(A) in text
    assert all(u not in text for u in UNITS) and trd.SERIAL not in text


def test_without_a_window_panel_the_gate_reads_the_keep_facts(tmp_path, monkeypatch):
    w = _keep_on_a(tmp_path)
    _check_b_not_installed(w)
    base = Path(w.runner.base)
    monkeypatch.setattr(ar, 'default_base', lambda: base)
    monkeypatch.setattr(an, 'ACTIVE', None)         # the panel failed to load in this window
    assert an.pc_screen_gate() == 'keep'
    assert an.pc_screen_gate(A) == 'keep'
    assert an.pc_screen_gate(B) is None
    from gui import stream
    assert stream._analog_gate() == 'keep'          # the PC screen's Start (gui/stream.py run_session)
    (base / an.PANEL_STATE).write_text('{"keep_goggles": [', encoding='utf-8')
    assert an.pc_screen_gate(B) == 'keep'           # facts that cannot be read: the PC screen waits
    (base / an.PANEL_STATE).unlink()
    assert an.pc_screen_gate() is None              # nothing kept on this PC


def test_keep_gate_reads_the_old_flag_and_refuses_broken_facts():
    assert an.keep_gate({'keep': True}, B) == 'keep'                # the PC-wide flag: every goggles wait
    assert an.keep_gate({an.KEEP_FACTS: 'x'}, B) == 'keep'
    assert an.keep_gate({an.KEEP_FACTS: [1]}, B) == 'keep'
    assert an.keep_gate(None, B) == 'keep'
    assert an.keep_gate({}, None) is None
    assert an.keep_gate({an.KEEP_FACTS: [an.bus_key(A)]}, B) is None
    assert an.keep_gate({an.KEEP_FACTS: [an.bus_key(A)]}, None) == 'keep'


def test_the_key_is_the_unit_serial_of_the_bus_name_never_the_adb_serial():
    # D2: Goggles3-<SN> and e3t-<SN> (the same unit started by charging) share a key; anything else is unknown
    assert an.bus_key(A) == an.bus_key('e3t-753XN9N702FSPF') == an.goggles_key('753XN9N702FSPF')
    assert an.bus_key(A) != an.bus_key(B)
    for unknown in (None, '', 'Goggles3-', 'Integra-1234', 'DJI Mini', '987654321ABCDEF', 'Goggles3-AB/CD', 42):
        assert an.bus_key(unknown) is None, unknown
        assert an.keep_gate({an.KEEP_FACTS: [an.bus_key(A)]}, unknown) == 'keep', unknown


def test_a_restored_remove_clears_only_the_goggles_it_ran_on(tmp_path):
    w = trd.World(tmp_path, adb=SwitchAdb())
    w.pk._installed[w.pk.pkg.sha256] = {'version': 'v0.5.1-alpha', 'key': 'e3t_zv902/38460', 'at': 1,
                                        'writes': ['/vendor/tinkerglass/']}
    w.fp.state = 'on_at_power_on'
    for bus in (B, A):                              # both goggles read installed; A is on USB for the remove
        plug(w, bus)
        w.api.check()
    assert w.api.pc_screen_gate(A) == 'keep' and w.api.pc_screen_gate(B) == 'keep'
    # nothing left in memory (review 7m, D8: with needs_power_cycle true A waits for its power cycle instead,
    # test_analog_facts_1412b.py::test_a_known_key_end_or_remove_that_may_leave_the_analog_in_memory_...)
    w.fp.script['remove'] = {'final': tr.final('remove', 'not_installed', stock_now=True, needs_power_cycle=False)}
    assert w.api.remove()['ok']
    w.wait_state('removed')
    assert w.api.pc_screen_gate(A) is None
    assert w.api.pc_screen_gate(B) == 'keep'
