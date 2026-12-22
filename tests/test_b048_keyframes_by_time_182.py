"""Lane 182-b006 (B-006/B-048, 1.8.0 Goggles 3: stutters and freezes of up to ~2 s): on the ffmpeg path the forced
keyframes come by picture time, not by a count of pictures, so a change-driven capture (-fps_mode vfr) of 40-70
pictures a second cannot stretch the wait for the next keyframe past the keyframe period. -g stays the upper bound
in pictures. Merged with lane 182-startstall: for the first 5 s of picture time a keyframe every 15 pictures (the
receiver's 16-slot decode queue while DJI's decoder opens), on every encoder of the ffmpeg path.

The ffmpeg expression is evaluated here by a small translation to Python with ffmpeg's variables (n, n_forced,
prev_forced_n, prev_forced_t, t), its lazy if() and its st()/ld() variables (kept between pictures, 0 at the start);
offline ffmpeg 9.1 gave the same keyframe pictures (docs/wip/182-b006.md). No encoder, screen, adb or goggles."""
import ast
import math

import pytest

import eyepiece_pc as e

ENCODERS = ('h264_nvenc', 'h264_qsv', 'h264_amf', 'libx264')
TB = 0.01       # the encoder's time base at 100 asked: 1/fps (ddagrab's link rate, -fps_mode vfr)


def _opt(cmd, name):
    return cmd[cmd.index(name) + 1]


class _LazyIf(ast.NodeTransformer):
    """ffmpeg's if(c,a,b) evaluates only the branch it takes (a st() in the other branch must not run)."""

    def visit_Call(self, node):
        self.generic_visit(node)
        if isinstance(node.func, ast.Name) and node.func.id == 'IF':
            other = node.args[2] if len(node.args) > 2 else ast.Constant(0)
            return ast.IfExp(test=node.args[0], body=node.args[1], orelse=other)
        return node


def _ffmpeg_expr(expr):
    """The force_key_frames 'expr:' as a Python callable of ffmpeg's variables (the subset the sender uses)."""
    assert expr.startswith('expr:'), expr
    body = expr[len('expr:'):].replace('if(', 'IF(').replace('not(', 'NOT(')
    var = [0.0] * 10                # libavutil/eval.c: one set per parsed expression, kept between evaluations

    def st(i, x):
        var[int(i)] = x
        return x

    funcs = {
        'NOT': lambda x: 1 if x == 0 else 0,
        'mod': math.fmod, 'isnan': lambda x: 1 if math.isnan(x) else 0,
        'gte': lambda a, b: 1 if a >= b else 0, 'gt': lambda a, b: 1 if a > b else 0,
        'lte': lambda a, b: 1 if a <= b else 0, 'lt': lambda a, b: 1 if a < b else 0,
        'eq': lambda a, b: 1 if a == b else 0, 'st': st, 'ld': lambda i: var[int(i)],
    }
    tree = ast.fix_missing_locations(_LazyIf().visit(ast.parse(body, mode='eval')))
    code = compile(tree, '<force_key_frames>', 'eval')
    return lambda **v: eval(code, {'__builtins__': {}}, dict(funcs, **v))


def _key_times(expr, ticks, tb=TB):
    """The (picture, time s) ffmpeg forces to keyframes, for pictures at `ticks` of the time base `tb`."""
    f = _ffmpeg_expr(expr)
    keys, n_forced, prev_n, prev_t = [], 0, math.nan, math.nan
    for n, tick in enumerate(ticks):
        t = tick * tb
        if f(n=n, n_forced=n_forced, prev_forced_n=prev_n, prev_forced_t=prev_t, t=t):
            keys.append((n, t))
            n_forced, prev_n, prev_t = n_forced + 1, n, t
    return keys


def _vfr_ticks(pattern, seconds=10, start=0):
    """A change-driven capture: gaps of `pattern` ticks (10 ms each), repeated, for `seconds`."""
    ticks, tick, i = [], start, 0
    while tick < start + seconds / TB:
        ticks.append(tick)
        tick += pattern[i % len(pattern)]
        i += 1
    return ticks


def _force(encoder, keyframe_s=1):
    return _opt(e.encoder_command('ffmpeg', 'desktop', 100, 50, 0, keyframe_s, encoder=encoder), '-force_key_frames')


def _split_at_start(keys, t0):
    """Keys in the first START_KEYS_S seconds of picture time (from `t0`) and the ones after."""
    early = [k for k in keys if k[1] - t0 < e.START_KEYS_S - 1e-9]
    return early, keys[len(early):]


@pytest.mark.parametrize('encoder', ENCODERS)
@pytest.mark.parametrize('pattern', [(2, 2, 3), (2, 3), (1, 2, 1, 3, 2)], ids=['43fps', '40fps', '56fps'])
def test_a_slow_capture_waits_at_most_one_keyframe_period(encoder, pattern):
    ticks = _vfr_ticks(pattern)
    keys = _key_times(_force(encoder), ticks)
    worst_gap = max(pattern) * TB
    assert keys[0] == (0, 0.0)
    waits = [b[1] - a[1] for a, b in zip(keys, keys[1:])]
    # the old count of 100 pictures waited 100 / 43 = 2.3 s here
    assert max(waits) <= 1.0 + worst_gap + 1e-9, waits
    early, late = _split_at_start(keys, 0.0)
    # the start keys count pictures (the receiver's queue fills by pictures) and stop after 5 s of picture time
    assert [n for n, _ in early] == [n for n in range(len(ticks)) if n % 15 == 0 and ticks[n] * TB < 5 - 1e-9]
    assert len(late) >= 5


@pytest.mark.parametrize('encoder', ENCODERS)
@pytest.mark.parametrize('keyframe_s', [1, 2, 0.5])
def test_full_rate_start_keys_then_the_period_and_g_stays_the_bound(encoder, keyframe_s):
    cmd = e.encoder_command('ffmpeg', 'desktop', 100, 50, 0, keyframe_s, encoder=encoder)
    period = int(round(100 * keyframe_s))
    assert _opt(cmd, '-g') == str(period)
    keys = [n for n, _ in _key_times(_opt(cmd, '-force_key_frames'), list(range(1500)))]
    assert keys == list(range(0, 500, 15)) + list(range(495 + period, 1500, period))
    assert max(b - a for a, b in zip(keys, keys[1:])) == period          # -g is never the first to cut
    if encoder == 'libx264':
        params = dict(kv.split('=') for kv in _opt(cmd, '-x264-params').split(':'))
        assert params['keyint'] == params['min-keyint'] == str(period)
    if encoder == 'h264_amf':
        assert _opt(cmd, '-header_spacing') == str(period)


def test_a_clock_that_does_not_start_at_zero_gives_no_burst_of_keyframes():
    # flv framing runs with -copyts: t starts wherever the wall-clock stamp is; the 5 s count from the first picture
    ticks = _vfr_ticks((2, 3), start=537)
    keys = _key_times(_force('h264_nvenc'), ticks)
    early, late = _split_at_start(keys, 5.37)
    assert [n for n, _ in early] == list(range(0, 200, 15))                  # 40 a second: 200 pictures in 5 s
    assert all(b[0] - a[0] >= 15 for a, b in zip(keys, keys[1:]))          # never a burst
    assert [round(b[1] - a[1], 2) for a, b in zip(late, late[1:])] == [1.0] * (len(late) - 1)
    assert late[0][1] - early[-1][1] <= 1.0 + 0.03


def test_keyframe_force_expr_reads_the_period_in_seconds():
    assert e.keyframe_force_expr(100, 100) == ('expr:if(isnan(prev_forced_t),1+0*st(0,t),gte(t-prev_forced_t,0.995)'
                                               '+lt(t-ld(0),5)*gte(n-prev_forced_n,15))')
    assert 'gte(t-prev_forced_t,0.75)+' in e.keyframe_force_expr(50, 38)      # --keyframe-interval=0.75 at 50 asked
    assert 'mod(n' not in e.keyframe_force_expr(100, 300)
    # a GOP of 15 pictures or less gets no start keys: its own keys are at least as frequent at the full rate
    assert e.keyframe_force_expr(100, 10) == 'expr:if(isnan(prev_forced_t),1,gte(t-prev_forced_t,0.095))'
