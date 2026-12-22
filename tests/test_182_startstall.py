"""Lane 182-startstall (B-048): the start stall of the stock Goggles 3 receiver.

The receiver (natartos f51ba1d, mods/eyepiece/bridge/eyepiece_bridge.c) opens DJI's decoder only when the first key
picture reaches its decode thread (`decode_thread`: `if (!hw) { if (!a.key) ...; hw = hwdec_open(...) }`), and the
open blocks that thread. Its decode queue (`#define QCAP 16`, `q_push`) keeps filling meanwhile: a key picture empties
it (`if (a.key && g_qn > 1) q_clear_locked()`), a full queue empties it, drops the new picture and waits for the next
key picture (`decode queue overflow -> waiting for next keyframe`).

Bench 19.12.2026 (1.8.1 at 9dba3082, Goggles 3, 60 fps, one key picture a second): the first key picture reached the
goggles 4-19 ms after it was sent and was shown 362-2790 ms after that; then 59, 119 or 179 pictures were dropped
and the picture stood still another 188-617 ms. This model of the queue gives exactly those drop counts from the
measured open times, and checks that the encoder's key pictures keep the queue from overflowing while the decoder
opens. No encoder, screen, adb or goggles."""
import math

import pytest

import eyepiece_pc as e
from test_b048_keyframes_by_time_182 import ENCODERS, _key_times

QCAP = 16                       # eyepiece_bridge.c at f51ba1d: #define QCAP 16
# first key picture: received -> shown on the goggles, ms (frames.csv of runs r1..r9, receiver clock)
BENCH_OPEN_MS = {'r1': 1655, 'r2': 1627, 'r3': 1535, 'r4': 366, 'r5': 388, 'r6': 2790, 'r7': 793, 'r8': 764,
                 'r9': 362}
BENCH_DROPPED = {'r1': 119, 'r2': 119, 'r3': 119, 'r4': 59, 'r5': 59, 'r6': 179, 'r7': 59, 'r8': 59, 'r9': 59}


def _keys(fps, count, keyframe_s=1, encoder='h264_nvenc', ticks=None):
    """Which of `count` pictures (at the full rate, or at `ticks` of 1/fps) the real ffmpeg line of `encoder` makes
    key pictures: its `-force_key_frames` evaluated like ffmpeg does (test_b048_keyframes_by_time_182)."""
    cmd = e.encoder_command('ffmpeg', 'desktop', fps, 30, 0, keyframe_s, encoder=encoder)
    ticks = list(range(count)) if ticks is None else ticks
    forced = {n for n, _ in _key_times(cmd[cmd.index('-force_key_frames') + 1], ticks, 1.0 / fps)}
    return [n in forced for n in range(len(ticks))]


def _receiver(keys, fps, open_ms, pop_ms=1.0):
    """The stock receiver's q_push + decode thread. Returns (dropped, overflows, decoded [(picture, ms)])."""
    q, decoded = [], []
    state = dict(need_key=True, dropped=0, overflows=0, free_at=0.0, opened=False)

    def drain(until):
        while q:
            i, t_in = q[0]
            start = max(state['free_at'], t_in)
            if start > until:
                return
            q.pop(0)
            if not state['opened']:
                if not keys[i]:              # (re)start on an IDR
                    state['free_at'] = start
                    continue
                state['opened'] = True
                state['free_at'] = start + open_ms
            else:
                state['free_at'] = start + pop_ms
            decoded.append((i, state['free_at']))

    for i, key in enumerate(keys):
        t = i * 1000.0 / fps
        drain(t)
        if state['need_key'] and not key:
            state['dropped'] += 1
            continue
        state['need_key'] = False
        if key and len(q) > 1:
            state['dropped'] += len(q)
            q.clear()
        if len(q) == QCAP:
            state['dropped'] += len(q) + 1
            q.clear()
            state['need_key'] = True
            state['overflows'] += 1
            continue
        q.append((i, t))
    drain(math.inf)
    return state['dropped'], state['overflows'], decoded


@pytest.mark.parametrize('run', sorted(BENCH_OPEN_MS))
def test_model_gives_the_bench_drops_with_one_key_a_second(run):
    keys = [n % 60 == 0 for n in range(600)]                 # 1.8.1: expr:not(mod(n,60)) at 60 fps
    dropped, overflows, decoded = _receiver(keys, 60, BENCH_OPEN_MS[run])
    assert dropped == BENCH_DROPPED[run]
    assert overflows == (BENCH_DROPPED[run] + 1) // 60      # one or two "decode queue overflow" lines, r6 three
    assert decoded[1][0] == 60 * overflows                   # the next picture is the next key picture


@pytest.mark.parametrize('encoder', ENCODERS)
@pytest.mark.parametrize('fps', [60, 100])
@pytest.mark.parametrize('run', sorted(BENCH_OPEN_MS))
def test_no_overflow_and_no_wait_for_a_key_while_the_decoder_opens(fps, run, encoder):
    open_ms = BENCH_OPEN_MS[run]
    keys = _keys(fps, 10 * fps, encoder=encoder)
    dropped, overflows, decoded = _receiver(keys, fps, open_ms)
    assert overflows == 0, (run, fps, dropped)
    first, t_first = decoded[0]
    nxt, t_next = decoded[1]
    assert first == 0 and keys[nxt]
    assert t_next - t_first < 20, (run, fps, t_next - t_first)          # no stand-still after the first picture
    assert open_ms - nxt * 1000.0 / fps <= QCAP * 1000.0 / fps           # and it goes on from a fresh key picture


@pytest.mark.parametrize('encoder', ENCODERS)
@pytest.mark.parametrize('fps', [60, 100])
def test_after_the_start_one_key_a_second(fps, encoder):
    keys = [n for n, k in enumerate(_keys(fps, 20 * fps, encoder=encoder)) if k]
    early = [n for n in keys if n < 5 * fps]
    assert early == list(range(0, 5 * fps, e.START_KEY_EVERY))              # every 15 pictures for 5 s
    late = keys[len(early):]
    assert late == list(range(early[-1] + fps, 20 * fps, fps))               # then one a second, -g fps the bound


def test_the_start_is_5_s_of_picture_time_at_a_slow_capture():
    # 50 pictures a second at 100 asked (-fps_mode vfr): the start keys end at 5 s, not at picture 500
    ticks = list(range(0, 1000, 2))
    keys = [n for n, k in enumerate(_keys(100, 0, ticks=ticks)) if k]
    assert [n for n in keys if n < 250] == list(range(0, 250, 15))
    assert all(b - a == 50 for a, b in zip(keys[17:], keys[18:])) and keys[17] - keys[16] == 50


def test_a_short_gop_gets_no_extra_keys():
    keys = _keys(100, 600, keyframe_s=0.1)
    assert [n for n, k in enumerate(keys) if k] == list(range(0, 600, 10))
