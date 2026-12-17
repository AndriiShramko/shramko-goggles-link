"""1.7.1 analog lane, goggles-safety adversary 7f (595db4e..b4bb8bb, the Keep gate).

Invariant: the 1.7.0 PC screen never starts on goggles where something of the analog mode still runs or is left right
now. The contract (analog PR #137, `docs/goggles-link-contract.md`) says `stock_now` is true only "when nothing of ours
runs or is left right now", and `needs_power_cycle` is true for "a Temporary that still runs, a removed version still
in memory". The runner calls `remove`/`end` "restored" with stock_now false while needs_power_cycle is true (the change
lands at the next power-on), and the panel then clears the Keep fact and `try_up` at once: the PC screen may start
beside tgd's UI that still runs from this power-on (coexist design section 1: our inject kills tgd's UI, two
dji_glasses). These tests fail on b4bb8bb by design (the findings); a fix keeps the gate closed until a read of the
same goggles says stock_now true.
No goggles, no adb, no network: the stage-5 World of tests/test_analog_read.py.
"""
import test_analog_read as trd
import test_analog_runner as tr
from test_analog_keep_per_goggles import A, SwitchAdb, _keep_on_a

STILL = dict(stock_now=False, needs_power_cycle=True)     # "a removed version still in memory" (contract)


def test_a_remove_that_leaves_analog_in_memory_keeps_the_pc_screen_waiting(tmp_path):
    w = _keep_on_a(tmp_path)                        # install + usb-off done: the PC screen waits ('keep')
    w.fp.script['remove'] = {'final': tr.final('remove', 'not_installed', **STILL)}
    w.fp.script['status'] = {'final': tr.final('status', 'not_installed', **STILL)}
    assert w.api.remove()['ok']
    w.wait_state('removed')
    assert w.api._read.get('needs_power_cycle') is True
    assert w.api.pc_screen_gate(A) is not None      # tgd still runs from this power-on: no PC screen yet
    assert w.api.pc_screen_gate() is not None       # gui/stream.py's Start (serial not known)
    w.api.check()                                   # a Check before the power cycle reads the same goggles again
    assert w.api._read.get('state') == 'not_installed' and w.api._read.get('ok')
    assert w.api.pc_screen_gate(A) is not None
    assert w.api.pc_screen_gate() is not None
    w.fp.script['status'] = {'final': tr.final('status', 'not_installed', stock_now=True, needs_power_cycle=False)}
    # (after the power cycle: status reads stock_now true)
    w.api.check()
    # D7 (14.12 (2)): this Check of the same goggles (bus key A) reads stock and nothing in memory: it opens the gate
    assert w.api.pc_screen_gate(A) is None          # and only then the PC screen may start
    assert w.api.pc_screen_gate() is None and not w.api.facts()['held']
    assert 'remove' not in w.api.snapshot()['row']['actions']


def test_an_end_that_leaves_the_temporary_running_keeps_the_pc_screen_waiting(tmp_path):
    w = trd.World(tmp_path, adb=SwitchAdb())
    w.api.check()
    assert w.api.start(consent=True)['ok']
    w.wait_state('running')
    assert w.api.pc_screen_gate() == 'after_try'
    w.fp.script['end'] = {'final': tr.final('end', 'not_installed', **STILL)}
    w.fp.script['status'] = {'final': tr.final('status', 'not_installed', **STILL)}
    assert w.api.stop()['ok']
    w.wait_state('restored', 'removed', 'error', 'not_restored', 'idle')
    assert w.api.pc_screen_gate() is not None       # something of ours still runs now: no PC screen yet
