"""The native helper's late picture: it goes out when nothing newer is queued (as a late IDR always did), instead of
being dropped and costing a key picture. Agreed for the native path in the review of #160; live on DJI Goggles 3
(2026-12-06): 11 late drops in 100 s, each followed by a key picture, and 0 with this. The ffmpeg pipelines keep
the old rule."""
import eyepiece_pc as e
from test_native_sender_win import run_session


def _queue(alone):
    q = e.FreshQueue(60, 1, clock=lambda: 0.0)
    q.send_late_if_alone = alone
    asked = []
    q.on_need_idr = lambda: asked.append(1)
    return q, asked


def test_by_default_a_late_picture_is_dropped_even_when_alone():
    assert e.FreshQueue(60, 1).send_late_if_alone is False
    q, asked = _queue(False)
    q.put('P1', False, t=0.0)
    assert q.pick(0.050) is None                            # 50 ms old, the limit is 2 periods of 60 Hz = 33 ms
    assert q.dropped == 1 and asked == [1]


def test_a_late_picture_goes_out_when_nothing_newer_is_queued():
    q, asked = _queue(True)
    q.put('P1', False, t=0.0)
    assert q.pick(0.050) == ('P1', False)
    assert q.dropped == 0 and asked == []
    q.put('P2', False, t=0.060)                             # the chain goes on
    assert q.pick(0.065) == ('P2', False)


def test_a_late_picture_with_a_newer_one_behind_it_is_still_dropped():
    q, asked = _queue(True)
    q.put('P2', False, t=0.060)
    q.put('P3', False, t=0.070)
    assert q.pick(0.110) is None                            # P2 is late and P3 is newer: the chain breaks
    assert q.dropped == 2 and asked == [1]                  # P3 goes too, up to the key picture that was asked for


def test_a_late_disposable_picture_alone_goes_out_too():
    q, asked = _queue(True)
    q.put('N1', False, t=0.0, disposable=True)
    assert q.pick(0.050) == ('N1', False)
    assert q.dropped == 0 and asked == []


def test_while_waiting_for_a_key_picture_a_lone_picture_still_waits():
    # a broken chain is not mended by a late picture that is not a key picture
    q, asked = _queue(True)
    q.wait_for_key(0.0)
    q.put('P1', False, t=0.0)
    assert q.pick(0.050) is None
    q.put('I1', True, t=0.060)
    assert q.pick(0.065) == ('I1', True)


def test_a_fresh_picture_is_untouched():
    q, asked = _queue(True)
    q.put('P1', False, t=0.0)
    assert q.pick(0.010) == ('P1', False)
    assert asked == []


def test_a_native_session_sets_it(monkeypatch, tmp_path):
    made = []

    class Recorded(e.FreshQueue):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            made.append(self)
    monkeypatch.setattr(e, 'FreshQueue', Recorded)
    _r, _g, _helper, _seen, _lines = run_session(monkeypatch, tmp_path, life_s=1.0)
    assert made and all(q.send_late_if_alone for q in made)
