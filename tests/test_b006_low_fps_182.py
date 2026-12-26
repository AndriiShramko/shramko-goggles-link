"""Lane 182-b006 (B-006: 40-67 fps that feels like 30 on the Goggles 3 at the default 30 Mbit/s).

1. The Goggles 3 `latency` and `fps` presets run at 1.8.1's 30 Mbit/s again (A/B fixes 20.12: 48 Mbit/s cost 10 ms of
   send->push p95 at Auto); `quality`, the buffer's byte cap and the bridge models keep their numbers.
2. A separate 3 s counters line (frame bytes, captured against asked fps, drops by kind); the stats line is untouched.
3. The window names a low rate's cause only when it is measured (the link); otherwise the game-load notice speaks.
4. Adversary review: the encoder buffer leaves 1.5 pictures under 1 MiB (50 fps / 50 Mbit/s keyframes), and the
   counters lines are never progress for the goggles' keep-alive.
"""
import json
import re
from pathlib import Path

import autotune
import eyepiece_pc as ep
import shramko_goggles_link as launcher
import timeline
from annexb import PtsClock
from gui import jsapi, stream

ROOT = Path(__file__).resolve().parent.parent
LANGS = sorted((ROOT / 'gui' / 'ui' / 'i18n').glob('*.json'))


# 1. presets ----------------------------------------------------------------------------------------------------------

def test_goggles3_default_presets_run_at_30_mbit():
    lat = autotune.limits(autotune.Options())                  # default on a desktop: latency
    fps = autotune.limits(autotune.Options(), hybrid=True)     # default on a hybrid laptop: fps
    assert (lat.preset, lat.fps, lat.mbit, lat.vbv_frames) == ('latency', 100, 30, 1)
    assert (fps.preset, fps.fps, fps.mbit, fps.vbv_frames) == ('fps', 100, 30, 2)
    assert autotune.PRESETS['latency']['mbit_cap'] == autotune.PRESETS['fps']['mbit_cap'] == 30
    assert autotune.limits(autotune.Options(preset='quality')).mbit == 50          # unchanged
    assert autotune.PRESETS['quality']['mbit_cap'] == autotune.MAX_MBIT == 60


def test_the_buffer_byte_cap_and_the_bridge_numbers_stay():
    cap_bits = int(ep.VBV_CAP_SHARE * (1 << 20)) * 8                               # 943,718 B, as before
    assert cap_bits == 7_549_744
    assert ep.vbv_size(50, 100, encoder='h264_nvenc') == (cap_bits, 'default', True)
    assert ep.vbv_size(30, 100, encoder='h264_nvenc') == (7_500_000, 'default', False)    # 250 ms at 30
    assert ep.vbv_size(50, 100, vbv_frames=1, encoder='h264_amf')[0] == 500_000    # AMF: the plan's 1 picture, kept
    import bridge_goggles2
    assert bridge_goggles2.BITRATE_CHOICES == (8, 10, 12, 16, 20, 24, 30, 32, 40)


def test_the_buffer_leaves_a_keyframe_room_under_1_mib_at_50_fps():
    # Adversary review: a keyframe can take the whole buffer plus one picture's refill (1,062,267 B measured on NVENC
    # at 50 fps / 50 Mbit/s under the old 943,718 B cut). The buffer leaves 1.5 pictures of the rate under 1 MiB.
    # Then measured: NVENC's first keyframe after a still picture ignores the buffer at 125,000 B a picture, so the
    # encoder gets at most 0.8 Mbit/s per picture a second (50 fps -> 40 Mbit/s); 100 fps keeps every number.
    mib = 1 << 20
    # (fps, set Mbit/s): (NVENC Mbit/s, NVENC buffer B, x264 and QSV buffer B)
    want = {(100, 30): (30, 937_500, 937_500), (100, 50): (50, 943_718, 943_718), (100, 60): (60, 936_076, 936_076),
            (50, 30): (30, 936_076, 936_076), (50, 50): (40, 898_576, 861_076), (50, 60): (40, 898_576, 823_576),
            (60, 50): (48, 898_576, 892_326)}
    for (fps, set_mbit), (nv_mbit, nv_size, other_size) in want.items():
        assert ep.encoder_mbit(fps, set_mbit, 'h264_nvenc') == nv_mbit, (fps, set_mbit)
        assert nv_mbit * 1_000_000 // 8 // fps <= 100_000, (fps, set_mbit)
        for enc in ('h264_nvenc', 'libx264', 'h264_qsv'):
            enc_mbit, size = (nv_mbit, nv_size) if enc == 'h264_nvenc' else (set_mbit, other_size)
            mbit, picture = set_mbit, enc_mbit * 1_000_000 // 8 // fps
            bits, _src, _cut = ep.vbv_size(mbit, fps, encoder=enc)
            assert bits == size * 8, (enc, fps, mbit, bits // 8)
            assert bits // 8 + 1.5 * picture <= mib, (enc, fps, mbit)
            args = ep._encoder_args(enc, fps, mbit, 1)
            assert int(args[args.index('-bufsize') + 1]) == size * 8, (enc, fps, mbit)
            assert args[args.index('-b:v') + 1] == args[args.index('-maxrate') + 1] == str(enc_mbit * 1_000_000)
    assert ep.encoder_mbit(50, 37.5, 'h264_nvenc') == 37.5 and ep.encoder_mbit(0, 50, 'h264_nvenc') == 50
    for enc in ('libx264', 'h264_qsv', 'h264_amf', 'h264_videotoolbox', ''):
        assert ep.encoder_mbit(50, 60, enc) == 60, enc                       # measured only on NVENC
    args = ep._encoder_args('h264_amf', 30, 30, 1)
    assert args[args.index('-b:v') + 1] == '30000000'                         # AMF keeps the 1.6.3 numbers
    assert ep.vbv_size(50, 50, encoder='h264_nvenc')[2] is True                     # cut, as the buffer line says
    assert ep.vbv_cap_bytes() == int(ep.VBV_CAP_SHARE * mib)                        # the bound without a rate stays
    # an over-cap step still shrinks the cut of this rate, never under its floor
    assert ep.vbv_size(50, 50, encoder='h264_nvenc', cap_steps=1)[0] == int(898_576 * 8 * ep.STEP_DOWN)
    assert ep.vbv_size(50, 50, encoder='h264_nvenc', cap_steps=99)[0] == int(898_576 * 8 * ep.VBV_CAP_FLOOR_SCALE)
    # a picture budget of 1 MiB or more: the floor, never a negative buffer
    assert ep.vbv_cap_bytes(60, 5) == ep.VBV_FLOOR_BITS // 8


# 2. counters ---------------------------------------------------------------------------------------------------------

def test_fresh_queue_splits_late_from_chain_drops():
    t = [0.0]
    q = ep.FreshQueue(100, 1, clock=lambda: t[0])
    q.put('k', True, 0.0)
    assert q.pick(0.001) == ('k', True)
    q.put('p1', False, 0.002)
    q.put('p2', False, 0.003)
    t[0] = 0.5                         # p1 and p2 are late; p3 is fresh but waits for the keyframe after them
    q.put('p3', False, 0.5)
    assert q.pick(t[0]) is None
    assert (q.dropped, q.late_dropped, q.chain_dropped) == (3, 2, 1)


S4 = b'\x00\x00\x00\x01'
AUD = S4 + b'\x09\xf0'


def _au(key, size):
    head = S4 + (b'\x67\x64\x00\x28\xac\xd9\x40\x78' + S4 + b'\x68\xeb\xe3\xcb' + S4 + b'\x65' if key else b'\x41')
    return AUD + head + b'\x88' * size


def test_the_reader_counts_every_picture_the_encoder_gave():
    aus = [_au(True, 900), _au(False, 100), _au(False, 300), _au(True, 700)]
    chunks = [b''.join(aus)]

    class Out:
        def read(self, _n):
            return chunks.pop(0) if chunks else b''

    stats = dict(filler_bytes=0, flow_counters=ep.FlowCounters())
    q = ep.FreshQueue(100, 1, clock=lambda: 10.0)
    ep.encoder_reader(Out(), q, ep.PileUpGuard(), stats, PtsClock(), clock=lambda: 10.0)
    got = stats['flow_counters'].take()
    assert got['frames'] == 4 and got['bytes'] == sum(len(a) for a in aus)
    assert got['max_bytes'] == len(aus[0]) and got['key_bytes'] == len(aus[0])
    assert stats['flow_counters'].take()['frames'] == 0                            # take() starts a new window


class Q:
    def __init__(self, late=0, chain=0, link=0):
        self.late_dropped, self.chain_dropped = late, chain
        self.link_dropped = link                    # 186-queue-freeze: of these, the ones of a link that did not keep up


def _stats(fc, sent, dropped=0, cap=0):
    return dict(flow_counters=fc, sent=sent, dropped=dropped, cap_dropped=cap, idr_over_cap=0,
                before_first_key_dropped=0)


def _fill(fc, frames, size, key_size):
    fc.add(key_size, True)
    for _ in range(frames - 1):
        fc.add(size, False)


def test_the_counters_line_is_its_own_line_and_carries_window_numbers():
    fc, fw = ep.FlowCounters(), ep.FlowWatch(clock=lambda: 100.0)
    _fill(fc, 300, 37_000, 400_000)
    out = fw.window(_stats(fc, sent=300), Q(), 3.0, 100, 30)
    assert len(out) == 1
    line = out[0]
    assert line.startswith(ep.FLOW_PREFIX) and line.startswith(launcher.FLOW_PREFIX)
    assert 'frame bytes avg %d max 400000 key 400000 budget 37500' % ((299 * 37_000 + 400_000) // 300) in line
    assert 'captured 100.0/100 fps sent 100.0' in line
    assert 'dropped late 0 chain 0 over-cap 0 first-key 0 goggles 0' in line
    # the stats line's readers never see it as a stats line, and the watchdog's shown counter is not in it
    assert not timeline.STATS_HEAD.search(line) and not timeline.STATS_TAIL.search(line)
    assert not launcher.plain_stats_line(line) and not re.search(r'shown \d+ dropped', line)
    # second window: deltas of the cumulative counters, not totals
    _fill(fc, 150, 10_000, 10_000)
    line2 = fw.window(_stats(fc, sent=420, dropped=5), Q(late=7, chain=20), 3.0, 100, 30)[0]
    assert 'captured 50.0/100 fps sent 40.0' in line2 and 'late 7 chain 20' in line2 and 'goggles 5' in line2


def _low_windows(fw, late, chain, frames=200, avg=10_000, key=50_000, sent_each=170, cap=0, n=2, link=0):
    fc, out, sent = ep.FlowCounters(), [], 0
    for i in range(n):
        _fill(fc, frames, avg, key)
        sent += sent_each
        out += fw.window(_stats(fc, sent=sent, cap=cap * (i + 1)), Q(late * (i + 1), chain * (i + 1), link * (i + 1)), 3.0, 100, 30)
    return out


def test_link_drops_give_one_link_line_after_two_windows():
    t = [100.0]
    fw = ep.FlowWatch(clock=lambda: t[0])
    # that a slow link's drops are counted as the link's: test_186_queue_freeze.py, with the real queue
    out = _low_windows(fw, late=10, chain=20, link=30)
    lows = [ln for ln in out if ln.startswith(ep.LOW_RATE_PREFIX)]
    assert lows == ['Low picture rate: 57 of 100 pictures a second reach the goggles; measured cause: link '
                    '(30 pictures lost on the way in 3 s).']
    assert stream.LOW_RATE_LINE.search(lows[0]).groups() == ('57', '100', 'link')
    assert not [ln for ln in _low_windows(fw, late=10, chain=20, link=30) if ln.startswith(ep.LOW_RATE_PREFIX)]  # < 60 s


def _lows(lines):
    return [ln for ln in lines if ln.startswith(ep.LOW_RATE_PREFIX)]


def test_a_capture_limit_with_full_picture_budgets_names_no_cause():
    # The reviewer's blame.py: NVENC at the lane's 100 fps / 50 Mbit/s, a capture of 70 pictures a second, every one
    # sent and shown. Real sizes fill the per-picture budget (62,500 B) and a keyframe takes 8+ budgets; 1.8.2 at
    # 05c13d4a said "measured cause: bitrate" for this capture limit.
    t = [0.0]
    fw, fc = ep.FlowWatch(clock=lambda: t[0]), ep.FlowCounters()
    out = []
    for i in range(4):
        _fill(fc, 210, 61_000, 707_000)
        out += fw.window(_stats(fc, sent=210 * (i + 1)), Q(), 3.0, 100, 50.0)
        t[0] += 3.0
    assert 'budget 62500 | captured 70.0/100 fps sent 70.0' in out[0]
    assert len(out) == 4 and not _lows(out)


def test_keyframes_over_the_cap_or_chain_drops_alone_name_no_cause():
    # blame.py's second case: keyframes over 1 MiB (and the pictures after them) are not a bitrate to raise
    assert not _lows(_low_windows(ep.FlowWatch(), late=0, chain=0, cap=3, n=3))
    assert not _lows(_low_windows(ep.FlowWatch(), late=0, chain=0, avg=37_000, key=400_000, n=3))
    # chain drops with no late or receiver drop follow a sized-cut doubt, not the link
    assert not _lows(_low_windows(ep.FlowWatch(), late=0, chain=30, n=3))
    w = ep.flow_numbers(dict(frames=200, bytes=0, max_bytes=0, key_bytes=0),
                        dict(late=0, chain=0, cap=0, first_key=0, goggles=30), 200, 3.0, 100, 50)
    assert ep.flow_cause(w) == 'link'                                    # receiver drops alone are the link
    assert not hasattr(ep, 'FLOW_BITS_AVG') and not hasattr(ep, 'FLOW_BITS_KEY')


def test_a_still_screen_or_a_busy_card_says_no_cause():
    # 64/s of an idle desktop: small pictures, nothing lost -> the counters show no cause (the step rule speaks)
    assert len(_low_windows(ep.FlowWatch(), late=0, chain=0, frames=192, avg=2_000, sent_each=192, n=3)) == 3
    # judge=False (paused, picture not confirmed): never a cause
    fw, fc = ep.FlowWatch(), ep.FlowCounters()
    for i in range(3):
        _fill(fc, 100, 10_000, 50_000)
        assert len(fw.window(_stats(fc, sent=100 * (i + 1)), Q(30 * (i + 1)), 3.0, 100, 30, judge=False)) == 1
    # a full rate is never low
    assert ep.flow_cause(ep.flow_numbers(dict(frames=300, bytes=0, max_bytes=0, key_bytes=0),
                                         dict(late=40, chain=0, cap=0, first_key=0, goggles=0), 300, 3.0, 100, 30)) is None


def test_the_launcher_keeps_counters_lines_out_of_progress_and_the_stats_count():
    logged, state = [], {'n': 0}
    flow = ep.FLOW_PREFIX + ' frame bytes avg 1 max 1 key 1 budget 1'
    low = 'Low picture rate: 57 of 100 pictures a second reach the goggles; measured cause: link (3 pictures).'
    assert launcher.LOW_RATE_PREFIX == ep.LOW_RATE_PREFIX
    for _ in range(12):
        assert launcher.flow_stats_line(flow, state, lambda ln, mark=True: logged.append(ln))
    assert launcher.flow_stats_line(low, state, lambda ln, mark=True: logged.append(ln))
    assert not launcher.flow_stats_line('send 99.0 fps avg | 30.0 Mbit/s', state, lambda ln, mark=True: None)
    assert logged == [flow, flow, low] and state['n'] == 0


def test_counters_lines_are_never_keep_alive_progress_on_a_frozen_picture():
    import deadman
    stats = '1.0 Mbit/s | shown 500 dropped 0 | send 70.0 fps | lat p50 9.0 p95 12.0 ms | shown 0.0 fps | paused False'
    flow = ep.FLOW_PREFIX + ' frame bytes avg 1 max 1 key 1 budget 62500 | captured 0.0/100 fps sent 0.0'
    low = 'Low picture rate: 0 of 100 pictures a second reach the goggles; measured cause: link (9 pictures lost).'
    marks = []
    orig = deadman.progress
    deadman.progress = lambda: marks.append(1)
    try:
        deadman.reset_stats_progress()
        log = deadman.stats_marking(lambda line: None)        # mac/goggles_link_mac.py, deploy_goggles3 (run_stream)
        log(stats)
        assert marks == [1]                                    # the first count is a picture
        for _ in range(20):                                    # `shown` stays at 500: a frozen picture
            log(stats)
            log(flow)
            log(low)
        assert marks == [1]
        log(stats.replace('shown 500', 'shown 650'))
        assert marks == [1, 1]
        assert deadman.FLOW_LINES == (ep.FLOW_PREFIX, ep.LOW_RATE_PREFIX)
    finally:
        deadman.progress = orig
        deadman.reset_stats_progress()


# 3. the window -------------------------------------------------------------------------------------------------------

STEP = ('autotune step-down: 100 fps 50.0 Mbit/s -> 50 fps 50.0 Mbit/s, restarting the encoder in the same connection '
        '(reason: low send fps 41.0/55 over 2 windows of 3 s, GPU 59 C; fps 100 to 50)')
LINK = 'Low picture rate: 61 of 100 pictures a second reach the goggles; measured cause: link (40 pictures lost).'
BITS = ('Low picture rate: 48 of 100 pictures a second reach the goggles; measured cause: bitrate (average picture '
        '37000 of its 37500 bytes, keyframe 400000 bytes, 0 over the 1 MiB cap).')


class S:
    def __init__(self):
        self.got = []

    def _emit(self, name, payload):
        self.got.append((name, payload))


def _notes(*lines):
    s = S()
    ev = stream.Events(s, 'receiver')
    for line in lines:
        ev.line(line)
    return [(p['id'], p.get('cause'), p['n']) for n, p in s.got if n == 'notice']


def test_a_low_rate_between_55_and_95_names_its_cause():
    assert _notes(LINK) == [('low_fps', 'link', 61)]
    assert _notes(BITS) == []                    # the 05c13d4a bitrate line is no notice (the sender no longer says it)
    assert not stream.LOW_RATE_LINE.search(BITS)


def test_a_step_under_55_keeps_the_game_load_advice():
    # 05c13d4a turned a step-down within 30 s of a cause line into that cause, so "cap the game's frame rate" never
    # showed. Now the step-down is always its own game_load notice, as in 1.8.1; a measured link is said beside it.
    assert _notes(BITS, STEP) == [('game_load', None, 41)]
    assert _notes(LINK, STEP) == [('low_fps', 'link', 61), ('game_load', None, 41)]
    assert _notes(STEP) == [('game_load', None, 41)]
    assert not hasattr(stream, 'LOW_CAUSE_S')


def test_home_shows_the_cause_in_every_language():
    home = (ROOT / 'gui' / 'ui' / 'screens' / 'home.html').read_text(encoding='utf-8')
    assert 'id="home-pic-lowfps"' in home and "low_fps: ['home-pic-lowfps', 'home.low_fps_link']" in home
    assert "'low_fps'" in jsapi.EVENTS['notice'] and 'home.low_fps_link' in jsapi.EVENTS['notice']
    shell = (ROOT / 'gui' / 'ui' / 'shell.html').read_text(encoding='utf-8')
    for text in (home, jsapi.EVENTS['notice'], shell):
        assert 'low_fps_bitrate' not in text                     # the bitrate cause is gone, its string too
    langs = {p.stem: json.loads(p.read_text(encoding='utf-8')) for p in LANGS}
    assert len(langs) >= 14
    key = 'home.low_fps_link'
    en = langs['en'][key]
    for name, data in langs.items():
        assert '{n}' in data[key] and len(data[key]) <= 160, (name, key)
        assert name == 'en' or data[key] != en, (name, key)
        assert 'home.low_fps_bitrate' not in data, name
    assert 'USB' in en
