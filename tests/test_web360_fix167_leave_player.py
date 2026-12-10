"""1.6.6 bug (the owner 09.12.2026 on his laptop, Goggles 3): "Смотрю видео, останавливаю его, хочу перейти на главную
страницу, нажимаю логотип, и меня выбрасывает из браузера" - and once, after the logo worked, "когда перешел на другое
окно, то окно браузера снова исчезло".

His logs (run-20261209-083410, -083831): `web360: stopped ('NoneType' object is not subscriptable)` and right after
it `web360: the browser window is closed`. Reproduced without goggles (headless Chrome on deovr.com, the product's
own Web360Session, a synthetic head): after the logo the DeoVR home page builds its teaser player; `detect` counts a
canvas with a drawing buffer, `open_adapter` then found no VISIBLE canvas (`proof.canvas_rect` None) and
`deovr_zoom_min(cdp, None)` subscripted it. The TypeError left `_engage` (it caught only CDPError), ended the
session thread, and the session's end closed its browser window.

Two layers, each tested here, each test fails on 1.6.6:
  1. `sites.open_adapter` without a visible canvas is "no player yet" (None, None, info), before AND after the direct
     hook's self-check; the DeoVR page helpers take a None rect without an error; our debugger is closed when the
     direct hook's set-up raises.
  2. `Web360Session._control`: an unexpected error in the page logic is one line with its type and place, the
     player is let go, the search goes on and the browser window stays; more than LOOP_ERRORS_MAX within
     LOOP_ERRORS_WINDOW_S make the tries rare (LOOP_REST_S), the window stays (an error on every poll is no spin).
No browser, no goggles, no network: fakes only."""
import queue
import threading

import pytest

from web360 import cdp_ws, proof, session, sites

MAX = getattr(session, 'LOOP_ERRORS_MAX', 5)          # 1.6.6 has no guard: the tests fail on what it does
WINDOW = getattr(session, 'LOOP_ERRORS_WINDOW_S', 60.0)

RECT = {'x': 0, 'y': 0, 'w': 1280, 'h': 720, 'dpr': 1}


class DeoCDP:
    """deovr.com as `open_adapter` sees it: detect says deovr (a canvas with a drawing buffer), the visible canvas
    rect comes from `rects` (one per call, the last repeats). Every input event is recorded."""
    dead = False

    def __init__(self, rects):
        self.rects = list(rects)
        self.sends, self.evals = [], []
        self.events = queue.Queue()
        self.listeners = []

    def evaluate(self, expr, timeout=30.0, **_k):
        self.evals.append(expr)
        if expr == sites.DETECT or "document.readyState==='complete'?" in expr:
            return {'site': 'deovr', 'fs': True, 'playing': True}
        if expr == proof.JS_CANVAS_RECT:
            return self.rects.pop(0) if len(self.rects) > 1 else self.rects[0]
        if expr == sites.CANVAS_INFO:
            return {'css': [1280, 720], 'px': [1280, 720], 'fs': True, 't': 1}
        if expr == sites.FS_STATE:
            return {'ok': True, 'fs': True}
        if expr == 'location.href':
            return 'https://deovr.com/'
        return None

    def send(self, method, params=None, timeout=None):
        self.sends.append((method, params or {}))
        return {}

    def send_nowait(self, method, params):
        self.sends.append((method, params))


def _inputs(cdp):
    return [m for m, _ in cdp.sends if m.startswith('Input.')]


# ---- layer 1: no visible canvas is "no player yet" ----

def test_no_visible_canvas_is_no_player_and_nothing_is_pressed(monkeypatch):
    """1.6.6: TypeError in deovr_zoom_min. Now (None, None, info) with site None, and no wheel, click or key reaches
    a page we did not take."""
    monkeypatch.setattr(sites, 'wait_canvas_stable', lambda cdp, **k: {'css': [0, 0], 'stable_ms': None})
    cdp = DeoCDP([None])
    a, notice, info = sites.open_adapter(cdp, direct=True)
    assert a is None and notice is None
    assert info.get('site') is None and info.get('no_canvas') is True
    assert _inputs(cdp) == []


class FakeDirect:
    """DeoVRDirect stand-in: the hook is found; `raise_in_locate` makes the set-up raise."""
    instances = []

    def __init__(self, cdp, say=None, raise_in_locate=False):
        self.cdp, self.closed, self.raise_in_locate = cdp, 0, raise_in_locate
        FakeDirect.instances.append(self)

    def install(self):
        pass

    def locate(self):
        if self.raise_in_locate:
            raise KeyError('breakpoint')
        self.location = None
        return True

    def close(self):
        self.closed += 1

    def set(self, *a, **k):
        pass

    def hfov(self, rect):
        return proof.hfov_from_vfov(30.0, rect['w'], rect['h'])


def test_canvas_gone_after_the_hook_is_no_player_and_the_hook_is_closed(monkeypatch):
    """The visible canvas goes away while the direct hook arms (the page changes during the self-check): no player
    yet, our debugger and breakpoint are taken out of the page, no gyroscope fallback on a page without a player."""
    FakeDirect.instances.clear()
    monkeypatch.setattr(sites, 'DeoVRDirect', FakeDirect)
    monkeypatch.setattr(sites, 'DeoVRGyro', lambda cdp: pytest.fail('gyroscope path on a page without a player'))
    monkeypatch.setattr(sites, 'wait_canvas_stable', lambda cdp, **k: {'css': [1280, 720], 'stable_ms': 1})
    monkeypatch.setattr(sites, 'wait_hook_runs', lambda cdp, **k: 1)
    monkeypatch.setattr(sites, 'deovr_zoom_min', lambda cdp, rect: None)
    cdp = DeoCDP([RECT, None])          # visible at the start, gone after the hook armed
    a, notice, info = sites.open_adapter(cdp, direct=True)
    assert a is None and notice is None and info.get('no_canvas') is True and info.get('site') is None
    assert FakeDirect.instances and all(x.closed >= 1 for x in FakeDirect.instances)


def test_an_error_while_the_hook_arms_closes_the_hook_and_is_raised(monkeypatch):
    """Our debugger never stays in a page when the set-up fails (the session's guard decides what comes next)."""
    FakeDirect.instances.clear()
    monkeypatch.setattr(sites, 'DeoVRDirect', lambda cdp, say=None: FakeDirect(cdp, raise_in_locate=True))
    monkeypatch.setattr(sites, 'wait_canvas_stable', lambda cdp, **k: {'css': [1280, 720], 'stable_ms': 1})
    monkeypatch.setattr(sites, 'deovr_zoom_min', lambda cdp, rect: None)
    with pytest.raises(KeyError):
        sites.open_adapter(DeoCDP([RECT]), direct=True)
    assert FakeDirect.instances and FakeDirect.instances[0].closed == 1


def test_deovr_page_helpers_take_no_rect():
    """The DeoVR helpers with no visible player: no error, nothing sent (1.6.6 raised TypeError in each)."""
    cdp = DeoCDP([None])
    assert sites.deovr_bar(cdp, None) == []
    assert sites.deovr_quality_top(cdp, None) is None
    sites.deovr_zoom_min(cdp, None)
    sites._escape(cdp, None)
    assert _inputs(cdp) == []


# ---- layer 2: the session's guard ----

class FakeBrowser:
    class proc:
        @staticmethod
        def poll():
            return None

    def __init__(self):
        self.closed = 0

    def close(self):
        self.closed += 1


def _session(monkeypatch, fail_times, stop_after_polls=40):
    """A session in its search state on a page where DETECT says deovr; `_engage` raises `fail_times` times (None:
    every time), then engages nothing. Returns (session, lines, browser, record) where `record` notes, at each poll,
    (browser closed count, alive, state)."""
    monkeypatch.setattr(session, 'POLL_S', 0.0)
    monkeypatch.setattr(session, 'LOOP_ERROR_PAUSE_S', 0.0, raising=False)   # 1.6.6 has none
    lines = []
    s = session.Web360Session('https://deovr.com/', {}, say=lines.append, status_every=1e9)
    s.browser = br = FakeBrowser()
    rec, polls = [], [0]
    cdp = DeoCDP([RECT])
    orig = cdp.evaluate

    def evaluate(expr, timeout=30.0, **k):
        if "document.readyState==='complete'?" in expr:
            polls[0] += 1
            rec.append((br.closed, s.alive, s.state))
            if polls[0] >= stop_after_polls:
                s._stop.set()
        return orig(expr, timeout, **k)

    cdp.evaluate = evaluate
    s.cdp = cdp
    s.state = 'search'
    s._alive = True
    calls = [0]

    def engage(site=None):
        calls[0] += 1
        if fail_times is None or calls[0] <= fail_times:
            proof.canvas_rect(s.cdp)['x']           # the 1.6.6 shape of the error: a None rect subscripted
        return None

    cdp.rects = [None]
    s._engage = engage
    return s, lines, br, rec, calls


def test_an_error_in_the_page_logic_keeps_the_session_and_the_window(monkeypatch):
    """1.6.6: the first error ended `_control` (and `_run` closed the browser). Now: two lines with the error's type
    and place, the search goes on (more polls after the errors), the browser is never closed by the loop."""
    s, lines, br, rec, calls = _session(monkeypatch, fail_times=2)
    s._control()                                    # returns at stop; 1.6.6 raised TypeError here
    said = [ln for ln in lines if ln.startswith('web360: the page changed under the 360 mode (')]
    assert len(said) == 2, lines
    assert 'TypeError' in said[0] and 'test_web360_fix167_leave_player.py:' in said[0], said[0]
    assert calls[0] > 2 and len(rec) >= 40          # the search went on after both errors
    assert br.closed == 0 and all(c == 0 for c, _, _ in rec)
    assert s.state == 'search' and s.adapter is None


def test_an_error_on_every_poll_rests_and_keeps_the_window(monkeypatch):
    """The guard is not a spin and not an end: an error on every try gives LOOP_ERRORS_MAX lines, then one try per
    rest (LOOP_REST_S); the session lives and the browser window is never closed."""
    s, lines, br, rec, calls = _session(monkeypatch, fail_times=None, stop_after_polls=10 ** 6)
    rests = []

    def rest(seconds):
        rests.append((seconds, calls[0]))
        if len(rests) == 4:
            s._stop.set()

    s._rest = rest
    s._control()                        # returns at stop; before: TypeError, and `_run` closed the window
    said = [ln for ln in lines if ln.startswith('web360: the page changed under the 360 mode (')]
    resting = [ln for ln in lines if ln.startswith('web360: the 360 mode keeps failing on this page (')]
    assert len(said) == MAX and len(resting) == 4 and 'TypeError' in resting[0], lines
    assert rests == [(session.LOOP_REST_S, MAX + n) for n in (1, 2, 3, 4)] and session.LOOP_REST_S >= 10
    assert br.closed == 0 and all(c == 0 for c, _, _ in rec)


def _ends_after(monkeypatch, what):
    """Polls of 0.1 s (a fake clock) until `_rest(30)` ends, when `what` happens at the fifth."""
    s, lines, br, rec, calls = _session(monkeypatch, fail_times=None)
    clock, n = [1000.0], [0]
    monkeypatch.setattr(session.time, 'monotonic', lambda: clock[0])

    class Stop:
        on = False

        def is_set(self):
            return self.on

        def wait(self, t):
            clock[0] += t
            n[0] += 1
            if n[0] == 5:
                if what == 'stop':
                    self.on = True
                elif what == 'nav':
                    s._nav = ('new', 'https://deovr.com/other')
                elif what == 'closed':
                    s.cdp.dead = True
            return self.on

    s._stop = Stop()
    s._rest(30.0)
    return clock[0] - 1000.0


@pytest.mark.parametrize('what, seconds', [('stop', 0.5), ('nav', 0.5), ('closed', 0.5), ('nothing', 30.0)])
def test_the_rest_ends_at_stop_on_the_next_page_or_with_the_window(monkeypatch, what, seconds):
    assert _ends_after(monkeypatch, what) == pytest.approx(seconds, abs=0.2)


def test_a_window_closed_during_the_rest_ends_the_session(monkeypatch):
    """The pilot closes the window while the 360 mode rests: the session ends as with any closed window."""
    s, lines, br, rec, calls = _session(monkeypatch, fail_times=None, stop_after_polls=10 ** 6)
    s._reconnect = lambda: False
    monkeypatch.setattr(s, '_drain', lambda: setattr(s.cdp, 'dead', calls[0] > MAX))
    t = threading.Thread(target=s._control, daemon=True)
    t.start()
    t.join(10)
    s._stop.set()
    assert not t.is_alive() and lines[-1] == 'web360: browser window closed; 360 mode off.', lines


def test_errors_far_apart_never_add_up(monkeypatch):
    """The count is per window: errors more than LOOP_ERRORS_WINDOW_S apart restart the search every time."""
    clock = [1000.0]
    monkeypatch.setattr(session.time, 'monotonic', lambda: clock[0])
    s, lines, br, rec, calls = _session(monkeypatch, fail_times=MAX + 3, stop_after_polls=60)
    orig = s._engage

    def engage(site=None):
        clock[0] += WINDOW + 1.0
        return orig(site)

    s._engage = engage
    s._control()
    said = [ln for ln in lines if ln.startswith('web360: the page changed under the 360 mode (')]
    assert len(said) == MAX + 3, lines


def test_the_stop_line_names_the_type_and_place():
    """`_run`'s last line, when the session does end on an error, says what and where (1.6.6: only the text)."""
    missing = None
    try:
        missing['x']        # the 1.6.6 error on purpose
    except TypeError as e:
        t = session._err_text(e, 200)
    assert t.startswith('TypeError: ') and 'not subscriptable' in t and 'test_web360_fix167_leave_player.py:' in t


def test_cdp_error_in_the_loop_is_not_the_guards(monkeypatch):
    """A page that does not answer is still the loop's own business (CDPError is handled inside, `PLAYER_STALL`):
    the guard sees nothing of a CDPError raised by the poll."""
    s, lines, br, rec, calls = _session(monkeypatch, fail_times=0, stop_after_polls=20)
    ev = s.cdp.evaluate

    def evaluate(expr, timeout=30.0, **k):
        if "document.readyState==='complete'?" in expr and len(rec) % 3 == 1:
            ev(expr, timeout, **k)
            raise cdp_ws.CDPError('Runtime.evaluate: timeout')
        return ev(expr, timeout, **k)

    s.cdp.evaluate = evaluate
    s._control()
    assert not [ln for ln in lines if ln.startswith('web360: the page changed under the 360 mode (')], lines


def test_the_guard_does_not_catch_base_exceptions(monkeypatch):
    """KeyboardInterrupt (and a test's pytest.fail) go through the guard untouched."""
    s, lines, br, rec, calls = _session(monkeypatch, fail_times=0)

    def engage(site=None):
        raise KeyboardInterrupt

    s._engage = engage
    with pytest.raises(KeyboardInterrupt):
        s._control()
    assert not lines


def test_guard_thread_safety_smoke(monkeypatch):
    """The guard runs in the session thread beside the pose pump: `_loop` with a pump and two errors ends at stop."""
    s, lines, br, rec, calls = _session(monkeypatch, fail_times=2)
    t = threading.Thread(target=s._loop, daemon=True)
    t.start()
    t.join(10)
    assert not t.is_alive()
    assert sum(1 for ln in lines if ln.startswith('web360: the page changed under the 360 mode (')) == 2


def test_no_canvas_is_said_once_per_page(monkeypatch):
    """Review of the fix: a DeoVR page without a visible player says one line (per page), so a report shows why
    head tracking did not start; the second poll on the same page says nothing new."""
    lines = []
    s = session.Web360Session('https://deovr.com/', {}, say=lines.append, status_every=1e9)
    s.cdp = DeoCDP([RECT])      # visible when `_engage` looks, gone for `open_adapter` (its answer below)
    s.fs = True
    monkeypatch.setattr(s, '_fullscreen', lambda *a, **k: True)
    monkeypatch.setattr(session, 'FS_RETRY_S', 0.0)      # both calls reach open_adapter
    seen = []
    monkeypatch.setattr(sites, 'open_adapter',
                        lambda cdp, **k: seen.append(1) or (None, None, {'site': None, 'no_canvas': True}))
    s._fs_retry_at = 0.0
    s._engage('deovr')
    s._engage('deovr')
    assert len(seen) == 2 and lines.count(session.NO_CANVAS_LINE) == 1, (seen, lines)
    assert s.adapter is None and s.state != 'track'


def test_view_key_while_the_player_is_hidden_says_why(monkeypatch):
    """Review of the fix: a view key while DeoVR's canvas is hidden is one line, not silence; quiet calls say
    nothing."""
    lines = []
    s = session.Web360Session('https://deovr.com/', {}, say=lines.append, status_every=1e9)
    s.cdp = DeoCDP([None])
    s.site = 'deovr'
    monkeypatch.setattr(proof, 'canvas_rect', lambda cdp: None)
    s._apply_view(quiet=True)
    assert lines == []
    s._apply_view(quiet=False)
    assert lines == [session.VIEW_WAITS_LINE]


# ---- lead 37: a hidden canvas takes no focus; a page error that repeats never closes the window ----

@pytest.mark.parametrize('visible', [False, True], ids=['hidden', 'visible'])
def test_a_hidden_deovr_canvas_takes_no_focus_and_no_full_screen(monkeypatch, visible):
    """DETECT counts a hidden canvas too, so on the home page every FS_RETRY_S the session asked for full screen and
    sent Page.bringToFront: the window came over the pilot's other window. Now only a visible canvas does that; the
    full-screen try is not spent either, so the video the pilot opens next gets it at once."""
    lines, tries = [], []
    s = session.Web360Session('https://deovr.com/', {}, say=lines.append, status_every=1e9)
    s.cdp = DeoCDP([RECT if visible else None])
    real = s._fullscreen
    monkeypatch.setattr(s, '_fullscreen', lambda: tries.append(1) or real() and False)     # never opens
    monkeypatch.setattr(sites, 'deovr_fullscreen', lambda *a, **k: None)
    s.cdp.evaluate = (lambda orig: lambda expr, timeout=30.0, **k: {'ok': False, 'fs': True} if expr == sites.FS_STATE
                      else orig(expr, timeout, **k))(s.cdp.evaluate)
    clock = [1000.0]        # three polls, FS_RETRY_S apart: three full-screen tries on 1.6.6
    monkeypatch.setattr(session.time, 'monotonic', lambda: clock.__setitem__(0, clock[0] + 0.5) or clock[0])
    monkeypatch.setattr(session.time, 'sleep', lambda s: None)
    for _ in range(3):
        s._engage('deovr')
        clock[0] += session.FS_RETRY_S
    front = [m for m, _ in s.cdp.sends if m == 'Page.bringToFront']
    if visible:
        assert len(tries) == 3 and len(front) == 3 and session.DEOVR_FS_LINE in lines
        return
    assert tries == [] and front == [] and _inputs(s.cdp) == []
    assert s._fs_retry_at == 0.0 and s.adapter is None and s.state != 'track'
    assert lines == [session.NO_CANVAS_LINE]
