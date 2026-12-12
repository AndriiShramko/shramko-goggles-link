"""The native helper's key pictures after the live runs on DJI Goggles 3 (2026-12-06): none every second, one when
the goggles need one (at most one request a second) and one by time, and a key picture budget with a one-picture
buffer. Together with the review notes of #195: the budget under the 1 MiB rule, a lock around the request gap, and
--keyframe-seconds / --keyframe-interval saying that they do not apply to the native path.

No GPU and no helper build here: the sender's side, a fake receiver's messages, and facts of the helper's source.
The key pictures themselves were measured with the real helper (windows-native/README.md, Key pictures).
"""
import socket
import struct
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

import ep_protocol as ep
import eyepiece_pc as e
import latency
import native_sender as native
from test_native_sender_win import run_session

ROOT = Path(__file__).resolve().parent.parent
CPP = (ROOT / 'windows-native' / 'sgl-capture-win.cpp').read_text(encoding='utf-8')
README = (ROOT / 'windows-native' / 'README.md').read_text(encoding='utf-8')


def _value(cmd, name):
    return cmd[cmd.index(name) + 1]


@pytest.fixture
def helper(monkeypatch):
    monkeypatch.setattr(native, 'helper_path', lambda *a, **k: 'helper.exe')


# ---------------------------------------------------------------- the helper's command line
def test_the_helper_command_has_no_key_options_unless_given():
    cmd = native.native_command('helper.exe', 0, 100, 30, 1)
    assert '--key-bytes' not in cmd and '--key-ms' not in cmd
    assert _value(cmd, '--keyint') == '100'                 # a hand-made command keeps the old meaning
    cmd = native.native_command('helper.exe', 0, 100, 30, 0, key_bytes=225000, key_ms=60000)
    assert _value(cmd, '--keyint') == '0'
    assert _value(cmd, '--key-bytes') == '225000' and _value(cmd, '--key-ms') == '60000'


def test_the_senders_native_command_asks_for_keys_on_request_and_by_time(helper):
    cmd = e.encoder_command('ffmpeg', 'desktop', 100, 30, 0, 1, capture=native.NATIVE, vbv_frames=1,
                            native_opts=dict(control=True))
    assert _value(cmd, '--keyint') == '0'                   # no key picture every second
    assert _value(cmd, '--key-ms') == str(native.NATIVE_KEY_SAFETY_MS)
    assert _value(cmd, '--key-bytes') == '225000'
    assert _value(cmd, '--vbv-frames') == '1'
    # --keyframe-seconds 3 (keyframe_s) does not change it
    assert e.encoder_command('ffmpeg', 'desktop', 100, 30, 0, 3, capture=native.NATIVE, vbv_frames=1) == \
        e.encoder_command('ffmpeg', 'desktop', 100, 30, 0, 1, capture=native.NATIVE, vbv_frames=1)


def test_no_key_budget_with_a_larger_buffer(helper):
    # the helper's ratio works with a one-picture buffer; with more, a key picture has the buffer's room
    for vbv in (0, 2, 3):
        cmd = e.encoder_command('ffmpeg', 'desktop', 100, 50, 0, 1, capture=native.NATIVE, vbv_frames=vbv)
        assert '--key-bytes' not in cmd, vbv
        assert _value(cmd, '--key-ms') == str(native.NATIVE_KEY_SAFETY_MS)


def test_the_probe_stays_as_it_was():
    seen = []

    def run(cmd, **k):
        seen.append(cmd)
        return SimpleNamespace(returncode=0, stderr=b'RESULT out 10')
    assert native.probe_native('helper.exe', 0, run=run) == (True, '')
    assert seen and '--key-ms' not in seen[0] and '--key-bytes' not in seen[0]


@pytest.mark.parametrize('fps, want', [(50, 450_000), (100, 225_000), (60, 375_000)])
def test_the_key_picture_budget_follows_the_frame_period(fps, want):
    assert native.key_picture_bytes(fps, e.vbv_cap_bytes()) == want


def test_the_key_picture_budget_keeps_the_1_mib_rule():
    # review note 1 of #195: below 21 fps the period alone asks for more than 1 MiB, which the helper refuses
    cap = e.vbv_cap_bytes()
    for fps in (1, 10, 20, 21, 24, 30):
        got = native.key_picture_bytes(fps, cap)
        assert got <= cap < 1 << 20, fps
    assert native.key_picture_bytes(10, cap) == cap
    assert '--key-bytes must be 0..1048576' in CPP and 'o.key_bytes > (1 << 20)' in CPP


# ---------------------------------------------------------------- the requests
def _requests(clock):
    asked = []
    control = SimpleNamespace(idr=lambda: asked.append(clock()))
    stats = {}
    return native.KeyRequests(lambda: control, stats, clock=clock), asked, stats


def test_key_requests_at_most_one_in_the_gap():
    now = [100.0]
    ask, asked, stats = _requests(lambda: now[0])
    assert ask() is True
    now[0] += native.KEY_REQUEST_GAP_S / 2
    assert ask() is False                                    # the receiver's second line in the same second
    now[0] += native.KEY_REQUEST_GAP_S
    assert ask() is True
    assert asked == [100.0, 100.0 + 1.5 * native.KEY_REQUEST_GAP_S]
    assert stats['key_requests'] == 2


def test_key_requests_from_two_threads_keep_the_gap():
    # review note 2 of #195: the reader thread and the sender thread both ask; the gap holds between them
    ask, asked, stats = _requests(lambda: 7.0)
    start = threading.Barrier(8)

    def hammer():
        start.wait()
        for _ in range(200):
            ask()
    threads = [threading.Thread(target=hammer) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(asked) == 1 and stats['key_requests'] == 1


def test_key_requests_without_a_running_helper_do_nothing():
    stats = {}
    ask = native.KeyRequests(lambda: None, stats, clock=lambda: 5.0)
    assert ask() is False and ask.after_send() is False
    assert 'key_requests' not in stats


def test_silence_from_the_goggles_asks_for_a_key_picture():
    now = [10.0]
    ask, asked, stats = _requests(lambda: now[0])
    assert ask.after_send() is False                         # no shown picture yet: nothing to judge
    stats['frame_t'] = 10.0
    now[0] = 10.0 + native.KEY_SILENCE_S - 0.01
    assert ask.after_send() is False                         # under 0.3 s is not silence yet
    now[0] = 10.0 + native.KEY_SILENCE_S + 0.01
    assert ask.after_send() is True
    now[0] += 0.5
    assert ask.after_send() is False                         # one request a second
    stats['frame_t'] = now[0]
    now[0] += 1.0
    assert ask.after_send() is True and len(asked) == 2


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
    assert stats['frame_t'] is not None                      # the clock of the last shown picture


def test_the_stock_receivers_log_line_asks_for_a_key_picture():
    calls = []
    stats = _stats(calls)
    _read([_log('hwdec: first frame'), _log('decode queue overflow -> waiting for next keyframe')], stats)
    assert len(calls) == 1 and len(stats['goggles_log']) == 2


def test_without_the_native_helper_nothing_is_asked():
    stats = _stats([])
    del stats['on_goggles_drop']                             # an ffmpeg pipeline: no one to ask
    _read([_frame(0), _frame(5), _log('decode queue overflow -> waiting for next keyframe')], stats)
    assert stats['dropped'] == 5


def test_a_native_session_wires_the_requests(monkeypatch, tmp_path):
    r, g, helper_lines, seen, lines = run_session(monkeypatch, tmp_path, life_s=2.5, needkey_at=1.0)
    assert any(ln.split()[1:] == ['idr'] for ln in helper_lines), helper_lines      # EP_NEEDKEY, through the gap


# ---------------------------------------------------------------- review note 3: the options say it
def test_keyframe_options_say_they_do_not_apply_to_the_native_path():
    args = SimpleNamespace(keyframe_interval=2.0, vbv_ms=None)
    line = e.tester_encoder_line(args, 100, native.NATIVE_ENCODER)
    assert '--keyframe-interval does not apply to --capture native' in line and '60 s' in line
    assert 'a keyframe every 2 s' in e.tester_encoder_line(args, 100, 'h264_nvenc')


def test_the_help_of_both_keyframe_options_names_the_native_path(capsys):
    with pytest.raises(SystemExit):
        e.parse_args(['--help'])
    text = ' '.join(capsys.readouterr().out.split())
    text = text[text.index(' options: '):]                  # the option list, not the usage line
    for name, after in (('--keyframe-seconds KEYFRAME_SECONDS', '--keyframe-interval SECONDS'),
                        ('--keyframe-interval SECONDS', '--vbv-ms MS')):
        part = text[text.index(name):text.index(after)]
        assert 'Not with --capture native' in part, part


# ---------------------------------------------------------------- the helper
def test_the_helper_makes_a_key_picture_by_time_in_the_screen_loop_only():
    loop = CPP[CPP.index('    // ---- loop: capture (newest wins)'):]
    assert '(o.key_ms > 0 && t_idr && t0 - t_idr >= (uint64_t)o.key_ms * 1000)' in loop
    assert 'if (idr) { since_idr = 1; want_idr = false; t_idr = t0; } else since_idr++;' in loop
    assert '--synthetic takes no --key-ms' in CPP
    assert 'if (o.frames < 0 || o.keyint < 0 || o.repeat_ms < 0 || o.key_ms < 0)' in CPP


def test_the_key_picture_budget_is_nvencs_ratio_with_a_one_picture_buffer():
    rate = CPP[CPP.index('    void set_rate(int fps, int bitrate, int vbv_frames) {'):]
    rate = rate[:rate.index('\n    }\n')]
    assert 'if (key_bytes_ > 0 && vbv_frames == 1) {' in rate
    assert 'std::max(1, std::min(15, (int)(key_bytes_ / pic + 0.5)))' in rate          # the driver ignores > 15
    assert 'e->open(dev, w, h, fps, o.bitrate, o.vbv_frames, o.key_bytes)' in CPP


def test_usage_start_line_and_readme_name_the_options():
    assert CPP.count('[--key-bytes N] [--key-ms MS]') == 2  # the header comment and usage()
    assert ', a key picture at least every %.0f s' in CPP and ', key pictures up to %d bytes' in CPP
    assert '| `--key-bytes N` |' in README and '| `--key-ms MS` |' in README
    assert '### Key pictures' in README
