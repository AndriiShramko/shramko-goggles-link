"""Lane 1103: the window warns while the analog package writes to the goggles' system memory.

The package (v0.8.0 and later) says it with three log lines, `HH:MM:SS KEEP THE GOGGLES ON / OVER / NOT SURE THAT IT IS
OVER`. No goggles, no adb: the runner's fake process of test_analog_runner.py with lines written into its run.log, the
real AnalogApi, the real Program, and the real shell.html in a headless browser.
"""
import json
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

import test_analog_panel as panel
import test_analog_read as tar
import test_analog_runner as tr
import test_gui_clean_stop as cs
from gui import analog as an
from gui import analog_runner as ar
from test_analog_wiring import _installed_world

KEEP = '12:00:01 KEEP THE GOGGLES ON: do not switch them off or unplug them'
OVER = '12:00:09 OVER: the writing has ended'
NOT_SURE = '12:00:09 NOT SURE THAT IT IS OVER: leave them on for one more minute'
KEYS = ('analog.charge_first', 'analog.stay.on_t', 'analog.stay.on', 'analog.stay.unsure_t', 'analog.stay.unsure',
        'analog.close.title', 'analog.close.body', 'analog.close.yes', 'analog.close.no')


# Edge gives no output in headless mode on some PCs (29.12, also on unchanged main): then Chrome shows the same page
BROWSERS = (panel.EDGE, r'C:\Program Files\Google\Chrome\Application\chrome.exe')


class Proc(tr.FakeProc):
    """`says`: {verb: [(gate, line), ...]}: each line is written once its gate (a threading.Event, or None) is open; the
    run goes on only when all are out, and ends then (`dies`: with no answer, as a process that was ended)."""

    def __init__(self, owner, argv, kw):
        super().__init__(owner, argv, kw)
        self.says = list(owner.says.get(self.verb, []))
        self.limit = time.monotonic() + 15              # a failed test opens no gate: its run ends by itself then

    def poll(self):
        if self.returncode is None and self.says:
            gate, line = self.says[0]
            if gate is None or gate.is_set() or time.monotonic() > self.limit:
                self.says.pop(0)
                if line:
                    with open(self.out / ar.RUN_LOG, 'ab') as f:
                        f.write(line.encode() + b'\n')
            return None
        if self.spec.get('dies'):
            self.returncode = 1
            return 1
        return super().poll()


class Popen(tr.FakePopen):
    says = {}

    def __call__(self, argv, **kw):
        self.calls.append((list(argv), kw))
        return Proc(self, list(argv), kw)


def _runner(tmp_path, says, script=None):
    fp = Popen(tmp_path / 'analog', script)
    fp.says = says
    return tr._fake_runner(tmp_path, popen=fp)


def _until(what, timeout=10):
    end = time.monotonic() + timeout
    while not what():
        assert time.monotonic() < end, 'timed out'
        time.sleep(0.005)


def _stays(events):
    return [(verb, data['state']) for kind, verb, data in events if kind == 'stay']


# -- the three lines ---------------------------------------------------------------------------------------------------
@pytest.mark.parametrize('line, want', [
    (KEEP, ar.STAY_ON), (OVER, ar.STAY_OVER), (NOT_SURE, ar.STAY_UNSURE), ('12:00:09 OVER', ar.STAY_OVER),
    ('KEEP THE GOGGLES ON', None), ('12:00:01 keep the goggles on', None), ('12:00:01 OVERHEATED', None),
    ('12:00:01 the pass is OVER', None), ('{"text": "12:00:01 KEEP THE GOGGLES ON"}', None), ('', None)])
def test_only_the_packages_own_lines_count(line, want):
    assert ar.stay_line(line) == want


def test_the_last_line_of_a_log_counts():
    assert ar.stay_in('\n'.join((KEEP, OVER, KEEP, 'x'))) == ar.STAY_ON
    assert ar.stay_in('\n'.join((KEEP, NOT_SURE))) == ar.STAY_UNSURE and ar.stay_in('fake run\n{}') is None


# -- the runner --------------------------------------------------------------------------------------------------------
def test_keep_and_over_twice_in_one_install(tmp_path):
    _s, _o, pkg = tr._pkg(tmp_path)
    says = {'install': [(None, x) for x in (KEEP, OVER, KEEP, OVER)]}
    r, _fp, events = _runner(tmp_path, says)
    run = r.start('install', pkg, accept_risk=True, **tr._args(tmp_path))
    assert run.wait(20) and run.outcome == 'done' and run.stay == ar.STAY_OVER
    assert _stays(events) == [('install', s) for s in ('on', 'over', 'on', 'over')]
    assert [d['text'] for k, _v, d in events if k == 'stay'][0] == KEEP[9:]
    assert [c[0] for c in r.power.calls] == ['begin', 'end']            # a write verb holds the sleep block all along


def test_a_try_keeps_the_pc_awake_only_while_it_writes(tmp_path):
    _s, _o, pkg = tr._pkg(tmp_path)
    gate, end = threading.Event(), threading.Event()
    r, _fp, events = _runner(tmp_path, {'try': [(None, KEEP), (gate, OVER), (end, '')]})
    run = r.start('try', pkg, accept_risk=True, **tr._args(tmp_path))
    _until(lambda: _stays(events))
    assert [c[0] for c in r.power.calls] == ['begin']
    gate.set()
    _until(lambda: [c[0] for c in r.power.calls] == ['begin', 'end'])
    assert not run.done.is_set()                                        # the Try itself goes on: the PC may sleep now
    end.set()
    assert run.wait(20) and [c[0] for c in r.power.calls] == ['begin', 'end']
    assert len({c[-1] for c in r.power.calls}) == 1                     # begun and ended by the thread that waits


@pytest.mark.parametrize('how', ['stop', 'close'])
def test_stop_and_the_end_of_the_window_wait_until_the_writing_is_over(tmp_path, how):
    _s, _o, pkg = tr._pkg(tmp_path)
    over, end = threading.Event(), threading.Event()
    r, fp, events = _runner(tmp_path, {'try': [(None, KEEP), (over, OVER), (end, '')]})
    run = r.start('try', pkg, accept_risk=True, **tr._args(tmp_path))
    _until(lambda: 'KEEP' in ar.log_text(run.run_dir))                  # written, perhaps not read by the window yet
    closed = r.close(timeout=0.3) if how == 'close' else r.request_stop() is not run
    assert not closed and run.stop_requested
    time.sleep(0.1)
    assert not (run.run_dir / ar.STOP_FILE).exists() and not run.done.is_set()
    over.set()
    _until((run.run_dir / ar.STOP_FILE).exists)                         # now the package gets the Stop
    end.set()
    assert r.close(timeout=20) and fp.verbs == ['try', 'end', 'status']
    assert [e[0] for e in events].count('stop_requested') == 1


def test_without_the_lines_a_stop_goes_out_at_once_and_nothing_is_said(tmp_path):
    _s, _o, pkg = tr._pkg(tmp_path)
    r, _fp, events = _runner(tmp_path, {}, {'try': {'until_stop': True}})
    run = r.start('try', pkg, accept_risk=True, **tr._args(tmp_path))
    r.request_stop()
    assert (run.run_dir / ar.STOP_FILE).exists() and r.close(timeout=20)
    assert _stays(events) == [] and r.power.calls == [] and run.stay is None


@pytest.mark.parametrize('lines, want', [((KEEP,), ['on', 'unsure']), ((KEEP, NOT_SURE), ['on', 'unsure']),
                                         ((KEEP, OVER), ['on', 'over']), ((), [])])
def test_a_run_that_dies_while_it_writes_counts_as_not_sure(tmp_path, lines, want):
    _s, _o, pkg = tr._pkg(tmp_path)
    r, _fp, events = _runner(tmp_path, {'install': [(None, x) for x in lines]}, {'install': {'dies': True}})
    run = r.start('install', pkg, accept_risk=True, **tr._args(tmp_path))
    assert run.wait(20) and run.outcome == 'failed'
    assert [s for _v, s in _stays(events)] == want and events[-1][0] == 'finished'


@pytest.mark.parametrize('last, want', [(OVER, 'over'), (None, 'unsure')])
def test_a_broken_reader_is_settled_from_the_whole_log_at_the_end(tmp_path, last, want):
    _s, _o, pkg = tr._pkg(tmp_path)
    gate = threading.Event()
    r, _fp, events = _runner(tmp_path, {'install': [(None, KEEP), (gate, last or '')]})
    run = r.start('install', pkg, accept_risk=True, **tr._args(tmp_path))
    _until(lambda: _stays(events))
    run.close_reader()
    _until(lambda: run.reader_broken)
    assert run.stay == ar.STAY_ON                                       # not known to be over: the message stays
    gate.set()
    assert run.wait(20) and run.stay == want


# -- the panel ---------------------------------------------------------------------------------------------------------
def _world(tmp_path, says, script=None):
    pushed = []
    fp = Popen(tmp_path / 'analog', script)
    fp.says = says
    w = tar.World(tmp_path, emit=lambda name, p: pushed.append((name, p)), runner_kw={'popen': fp})
    return w, pushed


def test_the_panel_shows_it_from_keep_to_over_and_pushes_each_change(tmp_path):
    gate = threading.Event()
    w, pushed = _world(tmp_path, {'install': [(None, KEEP), (gate, OVER)]})
    w.api.check()
    assert w.api.snapshot()['stay_on'] is None and w.api.install(consent=True)['ok']
    _until(lambda: w.api.stay_on())
    assert w.api.snapshot()['stay_on'] == {'state': 'on', 'text': KEEP[9:], 'left_s': None}
    assert w.api.cancel()['ok'] is False and w.runner.busy()            # Cancel never reaches a run
    gate.set()
    w.wait_state('installed')
    assert w.api.snapshot()['stay_on'] is None
    seen = [(p['stay_on'] or {}).get('state') for name, p in pushed if name == 'analog']
    assert 'on' in seen and seen[-1] is None


def test_not_sure_stays_for_one_more_minute_also_after_the_run(tmp_path):
    w, _pushed = _world(tmp_path, {'install': [(None, KEEP)]}, {'install': {'dies': True}})
    now = [1000.0]
    w.api._clock = lambda: now[0]
    w.api.check()
    w.api.install(consent=True)
    w.wait_state('error')
    assert w.api.stay_on() == {'state': 'unsure', 'text': None, 'left_s': 60.0}
    now[0] += 59.0
    assert w.api.stay_on()['left_s'] == 1.0
    now[0] += 1.0
    assert w.api.stay_on() is None and w.api.snapshot()['stay_on'] is None


def test_a_run_that_another_window_left_is_read_from_its_log(tmp_path):
    w, _pushed = _world(tmp_path, {})
    d = tmp_path / 'left'
    d.mkdir()
    (d / ar.RUN_LOG).write_text(KEEP + '\n', encoding='utf-8')
    live = [{'pid': 1, 'run_dir': str(d)}]
    w.runner.journal.live = lambda now=None: live[0]
    now = [5.0]
    w.api._clock = lambda: now[0]
    assert w.api.stay_on()['state'] == 'on'
    live[0] = None                                                      # it ended without an OVER
    assert w.api.stay_on()['state'] == 'unsure'
    now[0] += 61.0
    assert w.api.stay_on() is None and w.api.stay_on() is None
    live[0] = {'pid': 2, 'run_dir': str(d)}
    (d / ar.RUN_LOG).write_text(KEEP + '\n' + NOT_SURE + '\n', encoding='utf-8')
    assert w.api.stay_on()['state'] == 'unsure'
    now[0] += 61.0
    assert w.api.stay_on() is None and w.api.stay_on() is None          # the same line is not told twice


@pytest.mark.parametrize('read, want', [
    (None, False), ({'main': {'version': 'v0.6.1-alpha'}, 'installed_version': 'v0.5.4-alpha'}, False),
    ({'main': {'version': 'v0.8.0-alpha'}}, True), ({'main': {'version': 'v0.6.1'}, 'installed_version': 'v0.8.1'}, True),
    ({'main': {'version': 'v0.6.1'}, 'others': [{'version': 'v0.10.0-test'}]}, True), ({'main': {'version': '?'}}, False)])
def test_the_battery_line_comes_with_the_versions_that_write_there(read, want):
    assert an.writes_system_memory(read) is want


# -- the window's close button -----------------------------------------------------------------------------------------
class Panel:
    """analog.ACTIVE of these tests: `state` is what the package said last; closing() waits for the run, as the real one,
    and the real wait_over reads the run and the state here."""
    wait_over = getattr(an.AnalogApi, 'wait_over', None)

    def __init__(self, state='on'):
        self.state, self.over, self.waits = state, threading.Event(), 0
        self._state = 'idle'
        self._runner = SimpleNamespace(busy=lambda: bool(self.waits) and not self.over.is_set(),
                                       journal=SimpleNamespace(live=lambda: None))

    def stay_on(self):
        return {'state': self.state, 'text': None, 'left_s': None} if self.state else None

    def closing(self, timeout=None):
        self.waits += 1
        return self.over.wait(10)


@pytest.fixture
def window(monkeypatch):
    p = Panel()
    monkeypatch.setattr(an, 'ACTIVE', p)
    monkeypatch.setattr(an, '_CLOSE', [None])
    _core, _session, program, _reasons, bus = cs.make()
    cs.host.wire_analog_close(program)
    asked = []
    bus.sinks.append(lambda name, payload: asked.append(name) if name == 'close_ask' else None)
    page = an.AnalogPage(p)
    yield p, program, asked, page
    p.over.set()
    assert not program._closing.locked() or program.closed.wait(10)


def test_closing_asks_first_and_a_no_keeps_the_window(window):
    p, program, asked, page = window
    assert program.on_closing() is False and asked == ['close_ask'] and not program._closing.locked()
    page.close_window(False)
    assert not program._closing.locked() and p.waits == 0
    page.close_window(True)                         # no question is open: the page cannot close the window by itself
    assert not program._closing.locked()
    assert program.on_closing() is False and asked == ['close_ask'] * 2      # the next press asks again


def test_a_yes_closes_when_the_run_has_ended_and_shows_the_last_minute(window, monkeypatch):
    p, program, asked, page = window
    program.on_closing()
    page.close_window(True)
    _until(lambda: p.waits)
    assert not program.closed.is_set() and program.window.destroyed == 0
    assert program.on_closing() is False and asked == ['close_ask']          # it is closing: no second question
    p.state = 'unsure'
    p.over.set()
    assert not program.closed.wait(0.7) and program.window.destroyed == 0    # NOT SURE: the message is still to be read
    p.state = None
    assert program.closed.wait(10) and program.window.destroyed == 1


def test_without_a_write_the_window_closes_as_before(window):
    p, program, asked, _page = window
    p.state = None
    p.over.set()
    t0 = time.monotonic()
    assert program.on_closing() is False and program.closed.wait(5) and asked == []
    assert time.monotonic() - t0 < 0.45                                      # nothing runs: not one step of a wait


@pytest.mark.parametrize('how', ['x', 'gone', 'signal'])
def test_a_close_in_the_minute_after_not_sure_waits_for_its_rest(window, how):
    p, program, asked, _page = window
    p.state = 'unsure'
    p.over.set()
    go = {'x': program.on_closing, 'gone': lambda: program.on_gone('the page stopped polling'),
          'signal': lambda: program.on_signal(15)}[how]
    threading.Thread(target=go, daemon=True).start()
    assert not program.closed.wait(0.8) and program.window.destroyed == 0 and asked == []
    p.state = None
    assert program.closed.wait(5)


def test_a_closed_browser_tab_has_nobody_to_ask(window):
    p, program, asked, _page = window
    program.on_gone('the page was closed')
    assert not program.closed.wait(0.8)                                      # nobody to ask, but the write goes on
    p.state = None
    p.over.set()
    assert program.closed.wait(5) and asked == [] and p.waits >= 1


@pytest.mark.parametrize('how', ['x', 'signal'])
def test_a_stop_that_raises_never_closes_over_the_last_minute(window, monkeypatch, how):
    p, program, _asked, _page = window
    p.state = 'unsure'
    p.over.set()

    def broken(_desktop):
        raise OSError('the recording could not be saved')
    monkeypatch.setattr(cs.host, 'receive_closing', broken)
    raised = []

    def go():
        try:
            program._close_after_stop() if how == 'x' else program.on_signal(15)
        except OSError as e:
            raised.append(e)
    threading.Thread(target=go, daemon=True).start()
    assert not program.closed.wait(0.8)
    p.state = None
    assert program.closed.wait(5)
    _until(lambda: raised)


def _wired(monkeypatch, w):
    """The real panel `w.api` in a real Program: (program, the close questions asked, what the page may call)."""
    monkeypatch.setattr(an, 'ACTIVE', w.api)
    monkeypatch.setattr(an, '_CLOSE', [None])
    monkeypatch.setattr(an, 'WAIT_STEP_S', 0.05, raising=False)
    _core, _session, program, _reasons, bus = cs.make()
    cs.host.wire_analog_close(program)
    asked = []
    bus.sinks.append(lambda name, payload: asked.append(name) if name == 'close_ask' else None)
    return program, asked, an.AnalogPage(w.api)


def _on(w, state='on'):
    _until(lambda: (w.api.stay_on() or {}).get('state') == state)


def _left(w, tmp_path, *lines):
    """A run of another window: (its journal record in a list, write(line))."""
    d = tmp_path / 'left'
    d.mkdir()

    def write(line):
        with open(d / ar.RUN_LOG, 'ab') as f:
            f.write(line.encode() + b'\n')
    for line in ('fake run',) + lines:
        write(line)
    live = [{'pid': 1, 'run_dir': str(d)}]
    w.runner.journal.live = lambda now=None: live[0]
    return live, write


@pytest.mark.parametrize('how', ['yes', 'gone'])
def test_a_run_of_another_window_that_writes_holds_the_close(tmp_path, monkeypatch, how):
    monkeypatch.setattr(an, 'STAY_MORE_S', 0.5)
    w, _pushed = _world(tmp_path, {})
    live, write = _left(w, tmp_path, KEEP)
    program, asked, page = _wired(monkeypatch, w)
    if how == 'yes':
        assert program.on_closing() is False and asked == ['close_ask']
        page.close_window(True)
    else:
        program.on_gone('the page stopped polling')
    assert not program.closed.wait(1.5)                     # three times the bound of a run that says nothing
    write(OVER)
    write(KEEP)                                             # install says both twice
    assert not program.closed.wait(1.0)
    write(OVER)
    live[0] = None
    assert program.closed.wait(5)


@pytest.mark.parametrize('lines', [(), (KEEP, OVER)])
def test_a_run_of_another_window_that_does_not_write_holds_the_close_for_a_minute_only(tmp_path, monkeypatch, lines):
    monkeypatch.setattr(an, 'STAY_MORE_S', 1.0)
    w, _pushed = _world(tmp_path, {})
    _left(w, tmp_path, *lines)                              # it hangs: its record never goes away
    program, asked, _page = _wired(monkeypatch, w)
    t0 = time.monotonic()
    program.on_closing()
    assert program.closed.wait(8) and asked == [] and time.monotonic() - t0 >= 0.9


def test_a_step_of_the_panel_that_hangs_never_holds_the_window_for_ever(tmp_path, monkeypatch):
    monkeypatch.setattr(an, 'STAY_MORE_S', 1.0)
    w, _pushed = _world(tmp_path, {})
    program, _asked, _page = _wired(monkeypatch, w)
    w.api._state = 'writing'                                # about to start a run, says the panel; none comes
    t0 = time.monotonic()
    program.on_closing()
    assert program.closed.wait(8) and time.monotonic() - t0 >= 0.9

    def broken():
        raise OSError('the log cannot be read')
    naps = []
    w.api._state, w.api.stay_on = 'idle', broken
    w.api.wait_over(naps.append)
    assert 0.9 <= sum(naps) <= 1.2


def test_a_close_begun_before_the_write_also_waits_for_the_last_minute(tmp_path, monkeypatch):
    monkeypatch.setattr(an, 'STAY_MORE_S', 1.5)
    keep, end = threading.Event(), threading.Event()
    w, _pushed = _world(tmp_path, {'install': [(keep, KEEP), (end, NOT_SURE)]}, {'install': {'dies': True}})
    program, asked, _page = _wired(monkeypatch, w)
    w.api.check()
    assert w.api.install(consent=True)['ok']
    assert program.on_closing() is False and asked == []    # nothing to ask yet: the usual close begins
    keep.set()
    _on(w)
    end.set()
    _on(w, 'unsure')
    t0 = time.monotonic()
    assert program.closed.wait(8) and time.monotonic() - t0 >= 1.2 and w.api.stay_on() is None


def test_nothing_new_starts_in_a_window_that_closes(tmp_path, monkeypatch):
    monkeypatch.setattr(an, 'STAY_MORE_S', 1.5)
    end = threading.Event()
    w, _pushed = _world(tmp_path, {'install': [(None, KEEP), (end, NOT_SURE)]}, {'install': {'dies': True}})
    program, _asked, page = _wired(monkeypatch, w)
    w.api.check()
    w.api.install(consent=True)
    _on(w)
    program.on_closing()
    page.close_window(True)
    _until(lambda: getattr(w.api, '_ending', True))
    end.set()
    w.wait_state('error')
    ran = len(w.fp.verbs)
    assert w.api.check()['code'] == 'busy' and w.api.install(consent=True)['ok'] is False
    assert not w.runner.busy() and len(w.fp.verbs) == ran
    assert program.closed.wait(8) and len(w.fp.verbs) == ran and w.api.stay_on() is None


@pytest.mark.parametrize('verb', ['install', 'start'])
def test_a_close_during_the_status_before_a_verb_leaves_no_fact_of_it(tmp_path, monkeypatch, verb):
    monkeypatch.setattr(an, 'STAY_MORE_S', 1.5)
    go = threading.Event()
    w, _pushed = _world(tmp_path, {})
    program, _asked, _page_ = _wired(monkeypatch, w)
    w.api.check()
    before = dict(w.api._saved)
    w.fp.says = {'status': [(go, '')]}
    n = len(w.fp.verbs)
    t = threading.Thread(target=lambda: getattr(w.api, verb)(consent=True), daemon=True)
    t.start()
    _until(lambda: len(w.fp.verbs) > n)
    program.on_closing()
    _until(lambda: w.api._ending)
    go.set()
    t.join(8)
    assert program.closed.wait(8) and w.fp.verbs[n:] == ['status']
    assert dict(w.api._saved) == before


def _updating(tmp_path, monkeypatch, says):
    monkeypatch.setattr(an, 'POLL_S', 0.005)
    w = _installed_world(tmp_path)
    fp = Popen(tmp_path / 'analog', w.fp.script)
    fp.says, fp.state = says, 'on_at_power_on'
    w.fp = w.runner._popen = fp
    w.api.check()
    assert w.api.update(consent=True)['ok']
    return w


def test_an_update_ends_after_its_first_step_when_the_window_closes(tmp_path, monkeypatch):
    monkeypatch.setattr(an, 'STAY_MORE_S', 1.5)
    end = threading.Event()
    w = _updating(tmp_path, monkeypatch, {'remove': [(None, KEEP), (end, NOT_SURE)]})
    program, _asked, page = _wired(monkeypatch, w)
    _on(w)
    program.on_closing()
    page.close_window(True)
    _until(lambda: getattr(w.api, '_ending', True))
    end.set()
    w.wait_state('removed', 'power_cycle')
    assert w.api.status()['state'] == 'removed'             # not "switch them off and on, this window continues"
    nodes, w.nodes, w.adb.is_online = w.nodes, [], False    # the person does it all the same
    time.sleep(0.1)
    w.nodes, w.adb.is_online = nodes, True
    assert program.closed.wait(8) and 'install' not in w.fp.verbs and not w.runner.busy()


def test_the_second_step_of_an_install_still_runs_before_the_window_goes(tmp_path, monkeypatch):
    over, usb = threading.Event(), threading.Event()
    w, _pushed = _world(tmp_path, {'install': [(None, KEEP), (over, OVER)], 'usb-off': [(usb, '')]})
    program, _asked, page = _wired(monkeypatch, w)
    w.api.check()
    w.api.install(consent=True)
    _on(w)
    program.on_closing()
    page.close_window(True)
    over.set()
    _until(lambda: 'usb-off' in w.fp.verbs)
    assert not program.closed.wait(0.5)
    usb.set()
    assert program.closed.wait(8) and w.api.status()['state'] == 'installed'
    assert w.api._gate() == 'busy'                          # that was the last one, on any thread


def test_a_second_press_of_x_leaves_the_question_and_the_yes_counts(tmp_path, monkeypatch):
    over = threading.Event()
    w, _pushed = _world(tmp_path, {'install': [(None, KEEP), (over, OVER)]})
    program, _asked, page = _wired(monkeypatch, w)
    w.api.check()
    w.api.install(consent=True)
    _on(w)
    assert program.on_closing() is False and program.on_closing() is False and not program._closing.locked()
    page.close_window(True)
    over.set()
    assert program.closed.wait(8)


def test_a_question_that_nobody_answers_ends_with_the_write(tmp_path, monkeypatch):
    over = threading.Event()
    w, _pushed = _world(tmp_path, {'install': [(None, KEEP), (over, OVER)]})
    program, _asked, _page = _wired(monkeypatch, w)
    w.api.check()
    w.api.install(consent=True)
    _on(w)
    assert program.on_closing() is False
    over.set()
    w.wait_state('installed')
    assert program.on_closing() is False and program.closed.wait(5)          # the next X closes as ever


def test_the_window_that_build_makes_hears_the_answer(tmp_path, monkeypatch):
    from test_gui_adversary import fake_analog_panel
    monkeypatch.setattr(an, 'ACTIVE', None)
    monkeypatch.setattr(an, '_CLOSE', [None])
    monkeypatch.setattr(cs.host, 'analog_panel', fake_analog_panel(tmp_path, []))
    program = cs.host.build([], guard='held', core=cs.FakeCore())
    begun = []
    monkeypatch.setattr(program, '_start_close', lambda: begun.append(1))
    monkeypatch.setattr(program.desktop.analog._api, 'stay_on', lambda: {'state': 'on'})
    assert program.on_closing() is False and begun == []
    program.desktop.analog.close_window(True)
    assert begun == [1]


@pytest.mark.parametrize('last, age_s, want', [(KEEP, 5, 'unsure'), (NOT_SURE, 5, 'unsure'), (OVER, 5, None),
                                               (KEEP, 120, None)])
def test_a_window_opened_after_a_run_that_died_with_the_last_one(tmp_path, last, age_s, want):
    w, _pushed = _world(tmp_path, {})
    d = tmp_path / 'left'
    d.mkdir()
    (d / ar.RUN_LOG).write_text(last + '\n', encoding='utf-8')
    then = time.time() - age_s
    os.utime(d / ar.RUN_LOG, (then, then))
    w.runner.journal.write({'pid': 999999, 'create_time': 1, 'verb': 'install', 'run_dir': str(d), 'started': then})
    now = [5.0]
    w.api._clock = lambda: now[0]
    assert (w.api.stay_on() or {}).get('state') == want
    now[0] += 61.0
    assert w.api.stay_on() is None and w.api.stay_on() is None               # told once


# -- the texts and the page ----------------------------------------------------------------------------------------------
def test_every_language_has_its_own_texts():
    en = panel.EN
    assert len(panel.LANGS) == 15
    for f in panel.LANGS:
        d = json.loads(f.read_text(encoding='utf-8'))
        assert all(d.get(k, '').strip() for k in KEYS), f.name
        assert f.stem == 'en' or not [k for k in KEYS if d[k] == en[k]], f.name
    assert 'switch the goggles off' in en['analog.stay.on_t'] and 'unplug the cable' in en['analog.stay.on_t']
    assert 'even if another line here' in en['analog.stay.on'] and 'even if another line here' in en['analog.stay.unsure']
    assert 'one more minute' in en['analog.stay.unsure_t'] and 'at least half' in en['analog.charge_first']


def _snap(row, stay=None, charge=False, state='idle'):
    facts = next(c for c in panel.A2 if c['row'] == row)['facts']
    return {'state': state, 'still_working': False, 'step': None, 'last_code': None, 'last': None, 'news': None,
            'row': an.choose_row(facts), 'read': facts.get('read'), 'stay_on': stay, 'charge_first': charge}


def _page(tmp_path, **window):
    """What tests/u1103_stay_fake_api.js saw in the real page, with `window`'s names set before it loads."""
    browsers = [b for b in BROWSERS if os.path.exists(b)]
    if not browsers:
        pytest.skip('neither Edge nor Chrome on this PC')
    preamble = ''.join('window.%s = %s;' % (k, json.dumps(v).replace('</', '<\\/')) for k, v in window.items())
    srv, url = panel._serve(tmp_path, preamble)
    shutil.copy(Path(__file__).with_name('u1103_stay_fake_api.js'), tmp_path / 'ui' / 'fake.js')
    try:
        for n, browser in enumerate(browsers):
            r = subprocess.run([browser, '--headless=new', '--disable-gpu', '--user-data-dir=%s' % (tmp_path / ('b%d' % n)),
                                '--window-size=1100,680', '--virtual-time-budget=20000', '--dump-dom', url],
                               capture_output=True, timeout=120, text=True, encoding='utf-8', errors='replace')
            m = re.search(r'<pre id="stay-out">(.*?)</pre>', r.stdout, re.S)
            if m:
                break
    finally:
        srv.shutdown()
    assert m, 'no harness output: ' + r.stdout[-400:] + r.stderr[-400:]
    out = json.loads(m.group(1).replace('&quot;', '"').replace('&lt;', '<').replace('&gt;', '>').replace('&amp;', '&'))
    assert 'error' not in out, out
    return out


UNSURE = {'state': 'unsure', 'text': None, 'left_s': 50.0}


def test_the_window_shows_it_large_in_the_panel_and_without_it(tmp_path):
    on = {'state': 'on', 'text': 'KEEP THE GOGGLES ON <b>now</b>', 'left_s': None}
    out = _page(tmp_path, SNAPS={
        'none': _snap('ready'), 'on': _snap('ready', on, True, 'writing'), 'ready': _snap('ready', charge=True),
        'unsure': _snap('ready', UNSURE), 'old': _snap('ready'), 'cycle': _snap('ready', state='power_cycle'),
        'cycle_unsure': _snap('ready', UNSURE, state='power_cycle')})
    en = panel.EN
    assert out['none'] == {'bar': False, 'held': False}
    bar = out['on_closed']['bar']                                    # the panel is closed: the bar of every screen
    assert bar['shown'] and bar['inview'] and bar['ontop'] and bar['px'] >= 20, bar
    assert bar['width'] > 0.8 * out['on_closed']['main'] and not out['on_closed']['panel'] and out['on_closed']['held']
    for got in (out['on_open'], out['on_scrolled']['stay']):         # it stays in view while the panel scrolls
        assert got['shown'] and got['inview'] and got['ontop'] and got['px'] >= 20, got
        assert (got['title'], got['body']) == (en['analog.stay.on_t'], en['analog.stay.on'])
        assert got['said'] == on['text'] and got['tags'] == 0        # the package's sentence is text, never HTML
    assert out['on_scrolled']['scrolled'] > 0
    assert out['ask'] == {'shown': True, 'title': en['analog.close.title'], 'body': en['analog.close.body'],
                          'yes': en['analog.close.yes'], 'no': en['analog.close.no'], 'focus': 'ask-no'}
    assert out['again'] == {'shown': True, 'answers': 0}                 # a second X is no answer
    other = en['shell.reconnect_title']                                  # one question at a time, and no "no" by itself
    assert out['other'] == [other, other, 2, en['analog.close.title'], True]
    assert out['answers'] == [False, True, True]
    assert out['late'] is True                                           # an older answer never hides a newer event
    assert out['unsure']['stay']['title'] == en['analog.stay.unsure_t'] and not out['unsure']['held']
    assert out['over'] == {'panel': False, 'held': False}
    assert out['cycle'] == [False, en['analog.state.power_cycle']]       # "switch them off" only after the minute
    assert (out['charge_ready'], out['charge_old'], out['charge_on']) == (True, False, False)


def test_a_page_with_no_events_follows_the_run_of_another_window(tmp_path):
    on = {'state': 'on', 'text': None, 'left_s': None}
    snaps = {'quiet': _snap('run_live'), 'on': _snap('run_live', on), 'none': _snap('ready')}
    title = panel.EN['analog.stay.on_t']
    # opened before the first KEEP of an Install, which writes twice; after the run nobody asks any more
    assert _page(tmp_path, SNAPS=snaps, FIRST='quiet', THEN=['on', 'quiet', 'on', 'none', 'on']) == ['', title, '', title, '', '']


def test_a_page_opened_in_the_minute_after_a_run_that_died_says_it(tmp_path):
    snaps = {'unsure': _snap('ready', UNSURE), 'none': _snap('ready')}
    assert _page(tmp_path, SNAPS=snaps, FIRST='unsure', THEN=['none']) == [panel.EN['analog.stay.unsure_t'], '']
