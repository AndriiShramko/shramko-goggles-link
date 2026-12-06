"""The native sender after the live runs on DJI Goggles 3 (2026-12-06): the key picture budget, key pictures on
request and by time, the late picture that goes out when nothing newer is queued, the freshness limit that counts
with the screen's refresh rate, and what the goggles' receiver says about dropped pictures."""
import socket
import struct
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'eyepiece-pc'))
import ep_protocol as ep  # noqa: E402
import eyepiece_pc as e  # noqa: E402
import latency  # noqa: E402
import native_sender  # noqa: E402


def _value(cmd, name):
    return cmd[cmd.index(name) + 1]


# ---------------------------------------------------------------- the helper's command line
def test_helper_command_has_no_key_options_by_default():
    cmd = native_sender.native_command('helper.exe', 0, 100, 30, 1)
    assert '--key-bytes' not in cmd and '--key-ms' not in cmd
    assert _value(cmd, '--keyint') == '100'                 # the old meaning stays: fps x keyframe_s pictures


def test_helper_command_passes_the_key_options():
    cmd = native_sender.native_command('helper.exe', 0, 100, 30, 0, key_bytes=225000, key_ms=60000)
    assert _value(cmd, '--keyint') == '0'
    assert _value(cmd, '--key-bytes') == '225000'
    assert _value(cmd, '--key-ms') == '60000'


@pytest.mark.parametrize('fps, want', [(50, 450_000), (100, 225_000)])
def test_key_picture_budget_follows_the_frame_period(fps, want):
    assert e.key_picture_bytes(fps) == want


def test_the_senders_native_command_asks_for_keys_on_request_and_by_time(monkeypatch):
    monkeypatch.setattr(native_sender, 'helper_path', lambda *a, **k: 'helper.exe')
    cmd = e.encoder_command('ffmpeg', 'desktop', 100, 30, 0, 1, capture=native_sender.NATIVE, vbv_frames=1,
                            native_opts=dict(control=True))
    assert _value(cmd, '--keyint') == '0'                   # no key picture every second
    assert _value(cmd, '--key-ms') == str(e.NATIVE_KEY_SAFETY_MS)
    assert _value(cmd, '--key-bytes') == '225000'
    assert _value(cmd, '--vbv-frames') == '1'


def test_no_key_budget_with_a_larger_vbv(monkeypatch):
    # the scale behind --key-bytes works with a one-picture VBV; with more the key picture has the VBV's room
    monkeypatch.setattr(native_sender, 'helper_path', lambda *a, **k: 'helper.exe')
    cmd = e.encoder_command('ffmpeg', 'desktop', 100, 50, 0, 1, capture=native_sender.NATIVE, vbv_frames=2)
    assert '--key-bytes' not in cmd
    assert _value(cmd, '--key-ms') == str(e.NATIVE_KEY_SAFETY_MS)


# ---------------------------------------------------------------- the freshness limit and the requests
@pytest.mark.parametrize('fps, mode, want', [
    (100, (1920, 1080, 60), 60),        # a 60 Hz screen in a 100 fps stream: pictures are 16.7 ms apart
    (50, (1920, 1080, 60), 50),         # the stream is the slower one
    (100, (1920, 1080, 144), 100),
    (100, (1920, 1080, 0), 100),        # "hardware default": not known
    (100, None, 100),                   # no monitor name: not known
    (100, (1920, 1080, 5), 100),        # nonsense is not taken
])
def test_freshness_counts_with_the_screens_rate_when_it_is_the_slower_one(fps, mode, want):
    assert e.native_fresh_fps(fps, mode) == want


def test_key_requests_at_most_one_in_the_gap():
    now = [100.0]
    asked = []
    control = SimpleNamespace(idr=lambda: asked.append(now[0]))
    stats = {}
    ask = e.KeyRequests(lambda: control, stats, clock=lambda: now[0])
    assert ask() is True
    now[0] += e.KEY_REQUEST_GAP_S / 2
    assert ask() is False                                    # the receiver's second line in the same second
    now[0] += e.KEY_REQUEST_GAP_S
    assert ask() is True
    assert asked == [100.0, 100.0 + 1.5 * e.KEY_REQUEST_GAP_S]
    assert stats['key_requests'] == 2


def test_key_requests_without_a_running_helper_do_nothing():
    stats = {}
    ask = e.KeyRequests(lambda: None, stats, clock=lambda: 5.0)
    assert ask() is False
    assert 'key_requests' not in stats


# ---------------------------------------------------------------- the late picture
def _queue(alone):
    q = e.FreshQueue(60, 1, clock=lambda: 0.0)
    q.send_late_if_alone = alone
    asked = []
    q.on_need_idr = lambda: asked.append(1)
    return q, asked


def test_default_a_late_picture_is_dropped_even_when_alone():
    q, asked = _queue(False)
    q.put('P1', False, t=0.0)
    assert q.pick(0.050) is None                            # 50 ms old, limit 2 periods of 60 Hz = 33 ms
    assert q.dropped == 1 and asked == [1]


def test_native_a_late_picture_goes_out_when_nothing_newer_is_queued():
    q, asked = _queue(True)
    q.put('P1', False, t=0.0)
    assert q.pick(0.050) == ('P1', False)
    assert q.dropped == 0 and asked == []


def test_native_a_late_picture_with_a_newer_one_behind_it_is_still_dropped():
    q, asked = _queue(True)
    q.put('P2', False, t=0.060)
    q.put('P3', False, t=0.070)
    assert q.pick(0.110) is None                            # P2 is late and P3 is newer: the chain breaks
    assert q.dropped == 2 and asked == [1]                  # P3 goes too, up to the key picture that was asked for


def test_native_a_fresh_picture_is_untouched():
    q, asked = _queue(True)
    q.put('P1', False, t=0.0)
    assert q.pick(0.010) == ('P1', False)
    assert asked == []


# ---------------------------------------------------------------- what the receiver says
def _read(messages, stats):
    a, b = socket.socketpair()
    b.sendall(b''.join(messages))
    b.close()
    e.reader_loop(a, stats, SimpleNamespace(send=lambda p: None), threading.Event(), None)
    a.close()


def _stats(calls):
    return dict(window=e.FrameWindow(), shown=0, dropped=0, decode_us=0, goggles_log=[], lost=False,
                latency=latency.FrameJoin(), lat_lock=threading.Lock(), on_goggles_drop=lambda: calls.append(1))


def _frame(dropped):
    body = struct.pack('<QQQIIII', 1000, 50_000, 62_000, 0, 0, 0, dropped)
    return ep.header(ep.EP_FRAME, len(body)) + body


def _log(text):
    body = text.encode('utf-8')
    return ep.header(ep.EP_LOG, len(body)) + body


def test_a_rise_of_the_receivers_dropped_counter_asks_for_a_key_picture():
    calls = []
    stats = _stats(calls)
    _read([_frame(0), _frame(0), _frame(3), _frame(3), _frame(4)], stats)
    assert len(calls) == 2                                   # 0 -> 3 and 3 -> 4, not the repeats
    assert stats['dropped'] == 4 and stats['shown'] == 5
    assert stats['frame_t'] is not None                      # the clock of the last confirmed picture


def test_the_stock_receivers_log_line_asks_for_a_key_picture():
    calls = []
    stats = _stats(calls)
    _read([_log('hwdec: first frame'), _log('decode queue overflow → waiting for next keyframe')], stats)
    assert len(calls) == 1
    assert len(stats['goggles_log']) == 2


def test_without_the_native_helper_nothing_is_asked():
    stats = _stats([])
    del stats['on_goggles_drop']                             # an ffmpeg pipeline: no one to ask
    _read([_frame(0), _frame(5), _log('decode queue overflow → waiting for next keyframe')], stats)
    assert stats['dropped'] == 5
