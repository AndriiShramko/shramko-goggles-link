"""172-keep-screen task 2: the PC screen from the window on goggles with Analog FPV (Keep) installed (owner 14.12.2026:
"I install analog on the goggles and at any time I can connect them as a monitor").

2a  A PC screen start that hits the 'keep' gate answers 'analog_pause' with the P1 text (orchestrator/tg_coexist.py
    TEXTS['P1']) instead of the Remove text; the page's Continue is home.pause_analog(True), then the same start;
    WindowHooks.ask_pause says yes only for that one start (logged), else no with the no_dialog mark (P1_win).
2b  pc_screen_gate lets a Keep fact through only with that yes; facts that cannot be read, a Try and a power-cycle fact
    still refuse; the yes lives in the session thread only (the launcher's own gate in main() sees it, nothing else).
2c  The P1 question and its buttons have their keys in every maintained language file.
2d  The console keeps today's gate: no window yes reaches it.
No goggles, no adb, no launcher run: a fake core stands in for main() in the session thread.
"""
import json
import threading
from pathlib import Path

import pytest

import shramko_goggles_link as app  # noqa: F401 - puts orchestrator/ on sys.path
import test_analog_read as trd
import tg_coexist
import winpnp
from analog import panel as an
from gui import home
from gui import stream

UI = Path(__file__).resolve().parents[1] / 'gui' / 'ui'
A = 'Goggles3-753XN9N702FSPF'
KEY_A = an.bus_key(A)


class Core:
    """Stands in for LauncherCore: in the session thread it asks the launcher's own gate (analog/panel.py
    pc_screen_gate with no explicit yes, as shramko_goggles_link.analog_gate does) and P1 through WindowHooks."""

    def __init__(self):
        self.lines, self.seen, self.done = [], [], threading.Event()

    def launcher(self):
        return app

    def _log(self, line):
        self.lines.append(line)

    def run(self, options, events):
        hooks = stream.WindowHooks(self, app, events)
        events.checked.set()                     # the launcher's own checks passed (instance guard)
        self.seen.append({'gate': an.pc_screen_gate(), 'p1': hooks.ask_pause(tg_coexist.TEXTS['P1']),
                          'kind': events.kind})
        self.done.set()
        return 0, ''

    def stop_once(self):
        pass

    def web360_stop(self):
        pass


@pytest.fixture
def keep(tmp_path, monkeypatch):
    """A real panel (fake goggles) whose goggles got Keep, active in this window; no DJI Assistant 2."""
    monkeypatch.setattr(winpnp, 'dji_assistant_processes', lambda: [])
    w = trd.World(tmp_path)
    w.api.check()
    assert w.api.install(consent=True)['ok']
    w.wait_state('installed')
    monkeypatch.setattr(an, 'ACTIVE', w.api)
    assert an.pc_screen_gate() == 'keep'
    core = Core()
    return w, core, stream.Session(core, emit=lambda n, p: None)


def _start(s, kind='picture', opts=()):
    r = s.run_session(kind, list(opts))
    if r.get('ok'):
        assert s._core.done.wait(5)
        for _ in range(200):
            if not s.busy():
                break
            threading.Event().wait(0.01)
    return r


def test_the_window_asks_p1_in_the_words_of_the_console(keep):
    _w, core, s = keep
    assert stream.ANALOG_PAUSE_TEXT == tg_coexist.TEXTS['P1']
    r = _start(s)
    assert r['ok'] is False and r['error']['code'] == stream.ANALOG_PAUSE_CODE, r
    assert r['error']['text'] == stream.ANALOG_PAUSE_TEXT and 'Remove' not in r['error']['text']
    assert core.seen == [] and not s.busy()             # nothing started


@pytest.mark.parametrize('kind, opts', [('picture', []), ('web360', ['--web360=deovr']),
                                        ('play360', ['--play360=C:/v/x.mp4'])])
def test_continue_starts_once_with_the_yes_and_p1_is_answered_yes(keep, kind, opts):
    _w, core, s = keep
    assert _start(s, kind, opts)['error']['code'] == 'analog_pause'
    assert s.allow_pause(True) == {'ok': True, 'armed': True}
    r = _start(s, kind, opts)
    assert r['ok'], r
    assert core.seen == [{'gate': None, 'p1': True, 'kind': kind}]   # the launcher's own gate and P1, in its thread
    assert any('window answer to P1' in ln and 'yes' in ln for ln in core.lines)
    assert an.pc_screen_gate() == 'keep'                # outside that session thread nothing changed
    r = _start(s, kind, opts)                           # the next start was not asked: P1 again
    assert r['ok'] is False and r['error']['code'] == 'analog_pause' and len(core.seen) == 1


def test_cancel_a_stale_yes_and_another_kind_never_carry_the_yes(keep, monkeypatch):
    _w, core, s = keep
    assert s.allow_pause(False) == {'ok': True, 'armed': False}
    assert _start(s)['error']['code'] == 'analog_pause'
    s.allow_pause(True)
    r = _start(s, 'uninstall', ['--uninstall'])          # not a PC screen: today's Keep text, and the yes is used up
    assert r['ok'] is False and r['error']['code'] == 'analog_busy' and 'Remove' in r['error']['text']
    assert _start(s)['error']['code'] == 'analog_pause'
    monkeypatch.setattr(stream, 'PAUSE_YES_S', -1.0)    # a yes older than PAUSE_YES_S
    s.allow_pause(True)
    assert _start(s)['error']['code'] == 'analog_pause' and core.seen == []


def test_the_yes_never_passes_a_try_or_a_power_cycle_fact(keep):
    w, core, s = keep
    w.api._save(try_up=True)
    s.allow_pause(True)
    r = _start(s)
    assert r['ok'] is False and r['error']['text'] == stream.ANALOG_AFTER_TRY_TEXT and core.seen == []
    w.api._save(try_up=False, **{an.POWER_CYCLE_FACTS: [KEY_A]})
    s.allow_pause(True)
    r = _start(s, 'picture', ['--goggles', A])
    assert r['ok'] is False and r['error']['text'] == stream.ANALOG_POWER_CYCLE_TEXT and core.seen == []


def test_keep_gate_with_and_without_the_yes():
    kept = {an.KEEP_FACTS: [KEY_A]}
    assert an.keep_gate(kept, A) == 'keep' and an.keep_gate(kept, A, pause_ok=True) is None
    assert an.keep_gate({'keep': True}, None, pause_ok=True) is None
    assert an.keep_gate(dict(kept, try_up=True), A, pause_ok=True) == 'after_try'
    assert an.keep_gate(dict(kept, **{an.POWER_CYCLE_FACTS: [KEY_A]}), A, pause_ok=True) == 'power_cycle'
    assert an.keep_gate({an.KEEP_FACTS: 'x'}, A, pause_ok=True) == 'keep'      # facts that cannot be read
    assert an.keep_gate(None, A, pause_ok=True) == 'keep'


def test_without_the_yes_p1_is_no_with_the_no_dialog_mark(keep):
    _w, core, _s = keep
    events = stream.Events(stream.Session(core), 'picture')
    hooks = stream.WindowHooks(core, app, events)
    assert hooks.ask_pause(tg_coexist.TEXTS['P1']) is False
    assert getattr(hooks.ask_pause, 'no_dialog', False) is True      # tg_coexist.handover: P1_win, zero writes


def test_the_console_gate_never_sees_a_window_yes(keep, monkeypatch):
    w, _core, s = keep
    s.allow_pause(True)
    assert app.analog_gate(None) == 'keep'               # shramko_goggles_link's gate, console path (no session)
    monkeypatch.setattr(an, 'ACTIVE', None)              # the console without a window: panel-state.json only
    monkeypatch.setattr(an.ar, 'default_base', lambda: w.api._state_path.parent)
    monkeypatch.setattr(an.ar, 'journal_live', lambda base=None: None)
    assert app.analog_gate(None) == 'keep'
    with an.pause_consent(True):                         # only a window session thread carries it
        assert an.pc_screen_gate(None) is None
    assert an.pc_screen_gate(None) == 'keep'


def test_home_pause_analog_passes_only_a_true_yes():
    class S:
        def __init__(self):
            self.got = []

        def allow_pause(self, yes):
            self.got.append(yes)
            return {'ok': True, 'armed': yes}
    s = S()
    api = home.HomeApi(s, bus=None)
    assert api.pause_analog(True)['armed'] is True and api.pause_analog('yes')['armed'] is False
    assert api.pause_analog(None)['armed'] is False and s.got == [True, False, False]


def test_the_page_asks_p1_on_every_start_button_and_the_keys_are_translated():
    shell = (UI / 'shell.html').read_text(encoding='utf-8')
    assert '.then(r => analogPause(r, fn))' in shell and "r.error.code !== 'analog_pause'" in shell
    assert 'api.home.pause_analog(yes === true)' in shell
    keys = ('py.stream.analog_pause', 'shell.pause_analog_title', 'shell.pause_analog_yes', 'shell.pause_analog_no',
            'shell.pause_analog_left')
    en = json.loads((UI / 'i18n' / 'en.json').read_text(encoding='utf-8'))
    assert en['py.stream.analog_pause'] == stream.ANALOG_PAUSE_TEXT
    for lang in ('fr', 'hu', 'pl', 'ru', 'tr', 'uk', 'zh-Hans'):
        t = json.loads((UI / 'i18n' / ('%s.json' % lang)).read_text(encoding='utf-8'))
        assert all(isinstance(t.get(k), str) and t[k].strip() and t[k] != en[k] for k in keys), lang
        assert 'ANALOG' in t['py.stream.analog_pause'], lang          # the goggles' own menu item keeps its name
    for k in keys[1:]:
        assert ("'%s'" % k) in shell, k
