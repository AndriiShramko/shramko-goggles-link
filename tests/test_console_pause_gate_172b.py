"""172-keep-screen item 2 (lead 38): the console's `--cli --pause-analog` is the person's yes to P1 given on the
console, so the launcher's own PC screen gate (shramko_goggles_link.start_gate, review 7f call site in main) lets a
Keep fact of the Analog FPV panel through for that start. A Try that may still run, a power-cycle fact and facts that
cannot be read still refuse; a start without the flag keeps today's 'keep' refusal. The console reads only
panel-state.json here (no window). No goggles, no adb, the launcher is never run.
"""
import inspect

import pytest

import shramko_goggles_link as app
import test_analog_read as trd
import winpnp
from analog import panel as an

A = 'Goggles3-753XN9N702FSPF'
KEY_A = an.bus_key(A)
FLAG = app.PAUSE_ANALOG_FLAG


@pytest.fixture
def console(tmp_path, monkeypatch):
    """Goggles got Keep through a real panel (fake goggles); then the console without a window reads its file."""
    monkeypatch.setattr(winpnp, 'dji_assistant_processes', lambda: [])
    w = trd.World(tmp_path)
    w.api.check()
    assert w.api.install(consent=True)['ok']
    w.wait_state('installed')
    monkeypatch.setattr(an, 'ACTIVE', None)
    monkeypatch.setattr(an.ar, 'default_base', lambda: w.api._state_path.parent)
    monkeypatch.setattr(an.ar, 'journal_live', lambda base=None: None)
    return w


def test_the_flag_passes_a_keep_fact_and_no_flag_keeps_the_refusal(console):
    assert FLAG == '--pause-analog'
    assert app.start_gate(['--cli']) == 'keep' and app.start_gate(['--cli', '--goggles', A]) == 'keep'
    assert app.start_gate(['--cli', FLAG]) is None
    assert app.start_gate(['--cli', FLAG, '--goggles', A]) is None
    assert app.start_gate([FLAG, '--web360=deovr']) is None
    assert app.analog_gate(None) == 'keep' and app.analog_gate(None, pause_ok='yes') == 'keep'   # only a True yes
    assert app.analog_gate(None, pause_ok=True) is None


def test_the_flag_never_passes_a_try_or_a_power_cycle_fact(console):
    console.api._save(try_up=True)
    assert app.start_gate(['--cli', FLAG]) == 'after_try'
    console.api._save(try_up=False, **{an.POWER_CYCLE_FACTS: [KEY_A]})
    assert app.start_gate(['--cli', FLAG, '--goggles', A]) == 'power_cycle'
    assert app.start_gate(['--cli', FLAG]) == 'power_cycle'      # no --goggles: every stored fact blocks


def test_facts_that_cannot_be_read_still_refuse_with_the_flag(monkeypatch):
    def broken(*a, **k):
        raise RuntimeError('no panel')
    monkeypatch.setattr(an, 'pc_screen_gate', broken)
    assert app.start_gate(['--cli', FLAG]) == 'analog_busy'
    assert app.start_gate(['--cli']) == 'analog_busy'


def test_main_asks_the_gate_through_start_gate():
    src = inspect.getsource(app.main)
    assert 'gate = start_gate(argv)' in src and 'analog_gate(argv' not in src


def test_the_keep_refusal_names_the_way_forward_not_remove():
    keep = app.ANALOG_GATE_TEXTS['keep']
    assert FLAG in keep and 'PC screen' in keep and 'comes back by itself' in keep
    assert 'Remove' not in keep and 'does not work' not in keep
    for gate in ('after_try', 'power_cycle'):                  # their own texts: switch off and on, then Check
        assert 'off and on' in app.ANALOG_GATE_TEXTS[gate] and FLAG not in app.ANALOG_GATE_TEXTS[gate], gate
