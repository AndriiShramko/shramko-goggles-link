"""172-keep-screen item 1 (lead 38): goggles with Analog FPV (Permanent) this PC's panel never saw (Keep put on by
another laptop: no Keep fact here) pass the window's gate; deploy asks P1 through WindowHooks.ask_pause, which says no
(nobody was asked). Before: the window showed the console's P1_win words ("... --cli --pause-analog") as a red
problem. Now: that end is clean, its text is the P1 question (tg_coexist TEXTS['P1']), session_end carries the code
'analog_pause', the page asks P1 and Continue (home.pause_analog(True) -> Session.allow_pause) runs the same start
again (same kind and options), whose P1 is answered yes. Cancel, a new start or a Stop forget that start; the window
never takes the console's --pause-analog. No goggles, no adb, no launcher run: a fake core stands in for main().
"""
import inspect
import json
import threading
from pathlib import Path

import pytest

import shramko_goggles_link as app  # noqa: F401 - puts orchestrator/ on sys.path
import tg_coexist
import winpnp
from gui import home
from gui import jsapi
from gui import stream

UI = Path(__file__).resolve().parents[1] / 'gui' / 'ui'
A = 'Goggles3-753XN9N702FSPF'


class Core:
    """Stands in for LauncherCore.run: asks P1 through the window's hooks the way deploy does (tg_coexist.handover:
    no + the no_dialog mark = P1_win, else P1_no) and returns what LauncherCore.run returns for the launcher's
    Fatal(P1_win): (1, text). `checked`: the launcher's own checks passed before P1 (the real order)."""

    def __init__(self, checked=True, ask=True, hold=False):
        self.checked, self.ask, self.hold = checked, ask, hold
        self.lines, self.seen = [], []
        self.release = threading.Event()

    def launcher(self):
        return app

    def _log(self, line):
        self.lines.append(line)

    def run(self, options, events):
        hooks = stream.WindowHooks(self, app, events)
        if self.checked:
            events.checked.set()
        if not self.ask:
            self.seen.append({'kind': events.kind, 'options': list(options), 'p1': None})
            return 0, ''
        yes = hooks.ask_pause(tg_coexist.TEXTS['P1'])
        self.seen.append({'kind': events.kind, 'options': list(options), 'p1': yes})
        if self.hold:
            self.release.wait(5)
        if yes:
            return 0, ''
        return 1, tg_coexist.TEXTS['P1_win' if getattr(hooks.ask_pause, 'no_dialog', False) else 'P1_no']

    def request_stop(self):
        pass

    def interrupt(self, th):
        self.release.set()

    def stop_once(self):
        pass

    def web360_stop(self):
        pass


class Win:
    """A window: the session with its events; no Keep fact (the gate lets the start through), no DJI Assistant 2."""

    def __init__(self, monkeypatch, **core):
        monkeypatch.setattr(winpnp, 'dji_assistant_processes', lambda: [])
        self.gates = []
        monkeypatch.setattr(stream, '_analog_gate', lambda bus=None, pause_ok=False: self.gates.append(bus))
        self.events, self.ends = [], threading.Semaphore(0)
        self.core = Core(**core)
        self.s = stream.Session(self.core, emit=self._emit, start_wait_s=2.0)

    def _emit(self, name, payload):
        self.events.append((name, dict(payload)))
        if name == 'session_end':
            self.ends.release()

    def ended(self):
        assert self.ends.acquire(timeout=5), 'no session_end'
        for _ in range(500):
            if not self.s.busy():
                break
            threading.Event().wait(0.01)
        assert not self.s.busy()
        return [p for n, p in self.events if n == 'session_end'][-1]

    def statuses(self, state):
        return [p for n, p in self.events if n == 'status' and p.get('state') == state]


@pytest.fixture
def win(monkeypatch):
    return Win(monkeypatch)


def test_the_p1_end_is_a_clean_question_not_the_console_words(win):
    assert '--cli' in tg_coexist.TEXTS['P1_win'] and stream.ANALOG_PAUSE_TEXT == tg_coexist.TEXTS['P1']
    r = win.s.run_session('picture', ['--goggles', A])
    assert r == {'ok': True, 'kind': 'picture'}, r
    end = win.ended()
    assert win.core.seen == [{'kind': 'picture', 'options': ['--goggles', A], 'p1': False}]
    assert end['code'] == stream.ANALOG_PAUSE_CODE and end['clean'] is True and end['reason'] == 'ended', end
    # 172-c m5: the end card states what happened; the question is the page's dialog (code analog_pause)
    assert end['text'] == stream.ANALOG_PAUSE_END_TEXT and '--cli' not in end['text'] and 'cannot pause' not in end['text']
    last = [p for n, p in win.events if n == 'status'][-1]
    assert last['state'] == 'ended' and last['code'] == stream.ANALOG_PAUSE_CODE and '--cli' not in last['text']
    assert win.statuses('error') == []                    # no red Problem pill (shell.html: lastError only if clean false)
    assert any('window answer to P1' in ln and 'no' in ln for ln in win.core.lines)


@pytest.mark.parametrize('kind, opts', [('picture', ['--goggles', A]), ('web360', ['--web360=deovr']),
                                        ('play360', ['--play360=C:/v/x.mp4', '--goggles', A])])
def test_continue_starts_the_same_session_again_and_p1_is_yes(win, kind, opts):
    assert win.s.run_session(kind, list(opts))['ok']
    assert win.ended()['code'] == 'analog_pause'
    r = win.s.allow_pause(True)                           # home.pause_analog(True): Continue on the page
    assert r['ok'] is True and r['armed'] is True and r['restarted'] is True and r['kind'] == kind, r
    end = win.ended()
    assert win.core.seen == [{'kind': kind, 'options': opts, 'p1': False}, {'kind': kind, 'options': opts, 'p1': True}]
    assert 'code' not in end and end['clean'] is True and end['text'] != stream.ANALOG_PAUSE_TEXT
    assert any('window answer to P1' in ln and 'yes' in ln for ln in win.core.lines)
    assert win.s.allow_pause(True) == {'ok': True, 'armed': True}   # used once: a later yes restarts nothing
    assert len(win.core.seen) == 2


def test_home_pause_analog_restarts_through_the_session(win):
    api = home.HomeApi(win.s, bus=None)
    assert win.s.run_session('picture', [])['ok'] and win.ended()['code'] == 'analog_pause'
    r = api.pause_analog(True)
    assert r['ok'] and r['restarted'] is True
    win.ended()
    assert [x['p1'] for x in win.core.seen] == [False, True]
    assert 'restart' in inspect.getdoc(jsapi.HomeApi.pause_analog)


def test_cancel_forgets_that_start(win):
    assert win.s.run_session('picture', [])['ok'] and win.ended()['code'] == 'analog_pause'
    assert win.s.allow_pause(False) == {'ok': True, 'armed': False}
    assert win.s.allow_pause(True) == {'ok': True, 'armed': True}   # no restart after Cancel
    assert len(win.core.seen) == 1 and not win.s.busy()


def test_a_new_start_forgets_that_start(win):
    assert win.s.run_session('picture', [])['ok'] and win.ended()['code'] == 'analog_pause'
    win.core.ask = False
    assert win.s.run_session('web360', ['--web360=deovr'])['ok']
    win.ended()
    assert win.s.allow_pause(True) == {'ok': True, 'armed': True}
    assert [x['kind'] for x in win.core.seen] == ['picture', 'web360']


def test_an_end_before_the_start_answer_asks_through_that_answer(monkeypatch):
    w = Win(monkeypatch, checked=False)                   # P1 came before the launcher's checks passed
    r = w.s.run_session('picture', [])
    assert r['ok'] is False and r['error']['code'] == stream.ANALOG_PAUSE_CODE, r
    assert r['error']['text'] == stream.ANALOG_PAUSE_TEXT
    end = w.ended()
    assert 'code' not in end and end['clean'] is True     # one question only: the answer's (shell.html analogPause)
    assert w.s.allow_pause(True) == {'ok': True, 'armed': True}   # no restart kept: the page calls again()
    w.core.checked = True
    assert w.s.run_session('picture', [])['ok']
    w.ended()
    assert [x['p1'] for x in w.core.seen] == [False, True]


def test_a_stop_never_asks_p1_afterwards(monkeypatch):
    w = Win(monkeypatch, hold=True)
    assert w.s.run_session('picture', [])['ok']
    for _ in range(500):
        if w.core.seen:
            break
        threading.Event().wait(0.01)
    r = w.s.clean_stop('button')
    assert r['ok'] and r['clean'] is True, r
    end = w.ended()
    assert 'code' not in end and end['reason'] == 'button'
    assert w.s.allow_pause(True) == {'ok': True, 'armed': True} and len(w.core.seen) == 1


def test_other_kinds_are_never_turned_into_the_question(monkeypatch):
    w = Win(monkeypatch)
    assert w.s.run_session('uninstall', ['--uninstall'])['ok']
    end = w.ended()
    assert end.get('code') != stream.ANALOG_PAUSE_CODE and end['clean'] is False
    assert w.s.allow_pause(True) == {'ok': True, 'armed': True} and len(w.core.seen) == 1


@pytest.mark.parametrize('flag', ['--pause-analog', '--pause-analog=1'])
def test_the_window_refuses_the_console_yes(win, flag):
    assert stream.PAUSE_ANALOG_FLAG == app.PAUSE_ANALOG_FLAG
    win.s.allow_pause(True)
    r = win.s.run_session('picture', ['--goggles', A, flag])
    assert r['ok'] is False and r['error']['code'] == 'refused' and 'nothing was started' in r['error']['text']
    assert win.core.seen == [] and win.gates == [] and not win.s.busy()
    assert win.s._take_pause_yes('picture') is False      # the armed yes went with it


def test_the_page_asks_p1_on_that_session_end():
    shell = (UI / 'shell.html').read_text(encoding='utf-8')
    at = shell.index("p.code !== 'analog_pause'")
    block = shell[shell.rindex("ggl.on('session_end'", 0, at):shell.index('});', at)]
    for part in ("askUser('shell.pause_analog_title', 'py.stream.analog_pause', 'shell.pause_analog_yes', "
                 "'shell.pause_analog_no')", 'api.home.pause_analog(yes === true)', "ggl.t('shell.pause_analog_left')",
                 'c.error.text'):
        assert part in block, part
    en = json.loads((UI / 'i18n' / 'en.json').read_text(encoding='utf-8'))
    for k in ('py.stream.analog_pause', 'shell.pause_analog_title', 'shell.pause_analog_yes', 'shell.pause_analog_no',
              'shell.pause_analog_left', 'shell.could_not_start_error'):
        assert isinstance(en.get(k), str) and en[k].strip(), k
    assert "'analog_pause'" in jsapi.EVENTS['session_end']
