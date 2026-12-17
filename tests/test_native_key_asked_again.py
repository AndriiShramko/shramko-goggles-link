"""FreshQueue with the native helper: when the key picture a wait is for is dropped as late, the helper is asked
once more (eyepiece-pc/eyepiece_pc.py, FreshQueue.pick).

After a drop that breaks the reference chain, and after a pause, the sender waits for a key picture and the helper
is asked for one. That key picture can come out of the queue late with a newer picture behind it; then it is dropped
like any late picture. Nobody asked for another, so nothing went out until the helper's next key picture by time.
With the fake helper, which makes none, nothing went out at all: on a busy machine
tests/test_native_sender_win.py::test_session_asks_the_helper_for_an_idr_when_a_pause_ends failed 1 run in 68.

The queue runs on a clock of its own here, so no test depends on how busy the machine is. The last test goes the
whole way through a session with the fake helper; its late key picture is 100 s old against a limit of 10 s.
"""
import ep_protocol as ep
import eyepiece_pc as ep_pc
from test_native_sender_win import Pauser, run_session


def helper_queue(now):
    """A FreshQueue at 100 pictures a second (late = older than 20 ms) with the native helper's two hooks."""
    q = ep_pc.FreshQueue(100, 1, clock=lambda: now[0])
    asked, gone = [], []
    q.on_need_idr = lambda: asked.append(round(now[0], 3))
    q.on_drop = lambda: gone.append(round(now[0], 3))
    return q, asked, gone


def late_key_with_a_newer_picture(q, now, t):
    """A key picture stamped at t and a picture 10 ms behind it, seen by the sender 50 ms after the key picture."""
    q.put('key %.2f' % t, True, t)
    q.put('p %.2f' % t, False, t + 0.01)
    now[0] = round(t + 0.05, 3)
    return q.get(0)


def test_the_key_picture_after_a_pause_is_asked_for_again_when_it_is_dropped_as_late():
    now = [1.0]
    q, asked, gone = helper_queue(now)
    q.wait_for_key(1.0, held=True)                # a pause; at its end the session asks the helper itself
    assert late_key_with_a_newer_picture(q, now, 1.10) is None
    assert asked == [1.15] and len(gone) == 2 and q.need_idr
    assert (q.held, q.dropped) == (2, 0)          # still the pause's wait: held, not late
    q.put('key 2', True, 1.16)
    now[0] = 1.16
    assert q.get(0) == ('key 2', True) and not q.need_idr


def test_the_key_picture_after_a_broken_chain_is_asked_for_again_when_it_is_dropped_as_late():
    now = [0.0]
    q, asked, gone = helper_queue(now)
    q.put('p', False, 0.0)
    now[0] = 0.05
    assert q.get(0) is None and asked == [0.05]   # a late picture breaks the chain: the first request, as before
    assert late_key_with_a_newer_picture(q, now, 0.10) is None
    assert asked == [0.05, 0.15] and q.dropped == 3 and len(gone) == 3


def test_once_in_a_wait_and_the_restart_rule_counts_as_before():
    now = [0.0]
    q, asked, _gone = helper_queue(now)
    q.put('p', False, 0.0)
    now[0] = 0.05
    assert q.get(0) is None
    assert late_key_with_a_newer_picture(q, now, 0.10) is None
    assert late_key_with_a_newer_picture(q, now, 0.20) is None
    assert asked == [0.05, 0.15]                  # a sender that stays behind gets no key picture for each drop
    for i in range(5):                            # the pictures dropped while it waits ask for nothing
        q.put('p', False, 0.30 + i * 0.01)
        now[0] = 0.30 + i * 0.01
        assert q.get(0) is None
    assert asked == [0.05, 0.15]
    assert q.idr_wait_since == 0.05               # asking again does not start the wait again
    assert not q.need_restart(1.0)
    assert q.need_restart(2.40)                   # 2 keyframe periods without a key picture that could go out


def test_each_wait_may_ask_again():
    now = [0.0]
    q, asked, _gone = helper_queue(now)
    q.put('p', False, 0.0)
    now[0] = 0.05
    assert q.get(0) is None
    assert late_key_with_a_newer_picture(q, now, 0.10) is None
    q.put('key', True, 0.16)
    now[0] = 0.16
    assert q.get(0) == ('key', True)              # that wait is over
    q.put('p', False, 0.17)
    now[0] = 0.25
    assert q.get(0) is None                       # the chain breaks again: a new wait
    assert late_key_with_a_newer_picture(q, now, 0.30) is None
    assert asked == [0.05, 0.15, 0.25, 0.35]
    q.wait_for_key(0.40, held=True)               # every tick of a pause starts the wait again
    assert late_key_with_a_newer_picture(q, now, 0.50) is None
    assert asked[-1] == 0.55 and len(asked) == 5


def test_a_late_key_picture_with_nothing_newer_behind_it_goes_out_and_nobody_is_asked():
    now = [1.0]
    q, asked, gone = helper_queue(now)
    q.wait_for_key(1.0)
    q.put('key', True, 1.10)
    now[0] = 1.15
    assert q.get(0) == ('key', True)
    assert not asked and not gone and not q.need_idr


def test_ffmpeg_cannot_be_asked_and_drops_as_before():
    now = [1.0]
    q = ep_pc.FreshQueue(100, 1, clock=lambda: now[0])
    q.wait_for_key(1.0)
    assert q.on_need_idr is None
    assert late_key_with_a_newer_picture(q, now, 1.10) is None
    assert q.dropped == 2 and q.need_idr
    q.put('key', True, 1.16)
    now[0] = 1.16
    assert q.get(0) == ('key', True)


def test_session_the_picture_comes_back_when_the_key_picture_after_a_pause_was_dropped_as_late(monkeypatch, tmp_path):
    """The whole way: the key picture the session asks for when the pause ends reaches the queue together with the
    picture behind it, 100 s old. It is dropped, the helper is asked again and the picture is back."""
    monkeypatch.setattr(ep_pc, 'FRESH_PERIODS', 1000)       # late = older than 10 s: only the one made late here
    pauser = Pauser(0.8, 1.3)
    real_put = ep_pc.FreshQueue.put
    held_back = []                                          # the key picture, until the next picture comes
    handed_over = []

    def put(self, item, key, t=None, disposable=False):
        if pauser.resumed_t is None or handed_over:
            return real_put(self, item, key, t, disposable)
        if not held_back:
            if not key:
                return real_put(self, item, key, t, disposable)
            held_back.append((item, self.clock() if t is None else t))
            return None
        with self.cond:                                     # both at once: the sender sees a newer one behind it
            real_put(self, held_back[0][0], True, held_back[0][1] - 100.0)
            real_put(self, item, key, t, disposable)
        handed_over.append(1)
        return None
    monkeypatch.setattr(ep_pc.FreshQueue, 'put', put)
    r, g, helper, seen, lines = run_session(monkeypatch, tmp_path, life_s=2.8, idle=pauser)
    assert handed_over, (pauser.resumed_t, helper)
    keys = [t for t, mtype, flags, _ in g.msgs if mtype == ep.EP_VIDEO and flags & ep.EP_FLAG_KEY]
    assert [t for t in keys if t >= pauser.resumed_t], (keys, pauser.resumed_t)      # the picture is back
    # the session's own request when the pause ended, and the queue's when that key picture was dropped
    assert [ln.split()[1:] for ln in helper].count(['idr']) == 2, helper
