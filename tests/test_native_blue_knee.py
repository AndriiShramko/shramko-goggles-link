"""The native helper's `--blue-knee` for strong blue on Goggles 3 (#199): `--red-knee` for Cb, off unless asked.

No GPU and no helper build here, as in test_native_red_knee.py: the helper's command line, the tester's switch
$SHRAMKO_NATIVE_BLUE_KNEE, a session with the fake helper, and facts of the helper's source: the two knees of its
shader (run here in Python), the limits it refuses, and its start line. What the knees do in the goggles was read
blind on one pair (windows-native/README.md, Strong red and blue).
"""
import ast
import operator
import re
from pathlib import Path

import eyepiece_pc as ep_pc
import native_sender as native
from test_native_sender_win import run_session

ROOT = Path(__file__).resolve().parent.parent
CPP = (ROOT / 'windows-native' / 'sgl-capture-win.cpp').read_text(encoding='utf-8')
README = (ROOT / 'windows-native' / 'README.md').read_text(encoding='utf-8')
GOGGLES3 = '%g,%g' % native.GOGGLES3_BLUE_KNEE
SHADERS = CPP[CPP.index('static const char *kShaders = R"('):]
SHADERS = SHADERS[:SHADERS.index(')";')]
CHROMA = re.search(r'float2 ps_chroma\(V i\) : SV_Target \{(.*?)\n\}', SHADERS, re.S).group(1)


def test_the_command_names_the_knee_only_when_given():
    plain = native.native_command('h.exe', 0, 100, 40, 1, control=True, chroma_shift='2.25,0.5', red_knee='0.25,0.29')
    assert '--blue-knee' not in plain
    cmd = native.native_command('h.exe', 0, 100, 40, 1, control=True, chroma_shift='2.25,0.5', red_knee='0.25,0.29',
                                blue_knee='0.25,0.29')
    at = cmd.index('--blue-knee')
    assert cmd.count('--blue-knee') == 1 and cmd[at + 1] == '0.25,0.29'
    assert cmd[:at] + cmd[at + 2:] == plain              # nothing else changes, the red knee stays
    base = ep_pc.encoder_command('ffmpeg', 'desktop', 100, 40, 0, 1, capture=native.NATIVE,
                                 native_opts=dict(control=True, chroma_shift='2.25,0.5'))
    via = ep_pc.encoder_command('ffmpeg', 'desktop', 100, 40, 0, 1, capture=native.NATIVE,
                                native_opts=dict(control=True, chroma_shift='2.25,0.5', blue_knee='0.2,0.3'))
    at = via.index('--blue-knee')
    assert via[at + 1] == '0.2,0.3' and via[:at] + via[at + 2:] == base


def test_it_is_off_unless_the_switch_turns_it_on():
    env = native.BLUE_KNEE_ENV
    assert env == 'SHRAMKO_NATIVE_BLUE_KNEE' and GOGGLES3 == '0.15,0.29'
    for off in (None, '', 'off', 'no', '0', '0,0'):
        assert native.blue_knee('goggles3', env={} if off is None else {env: off}) == '', off
    for on in ('on', 'ON', ' on ', 'yes', '1'):
        assert native.blue_knee('goggles3', env={env: on}) == GOGGLES3, on
    assert native.blue_knee('goggles3', env={env: '0.2,0.3'}) == '0.2,0.3'
    for bad in ('abc', '0.25', '1,2,3', '0.3,0.25', '0.25,0.6', '-0.1,0.3', 'nan,0.3', '0.25;0.29'):
        assert native.blue_knee('goggles3', env={env: bad}) == '', bad
    # the two switches are independent
    assert native.blue_knee('goggles3', env={native.RED_KNEE_ENV: 'on'}) == ''
    assert native.red_knee('goggles3', env={env: 'on'}) == ''


def test_only_a_measured_model_has_numbers_for_on():
    assert native.BLUE_KNEES == {'goggles3': native.GOGGLES3_BLUE_KNEE}
    for other in ('n3', 'goggles2', 'integra', ''):
        assert native.blue_knee(other, env={native.BLUE_KNEE_ENV: 'on'}) == '', other
        assert native.blue_knee(other, env={native.BLUE_KNEE_ENV: '0.25,0.29'}) == '0.25,0.29', other


def test_the_helper_refuses_only_what_the_sender_never_sends():
    assert 'float bknee_k = 0, bknee_c = 0;' in CPP
    assert '!(o.bknee_k > 0 && o.bknee_k < o.bknee_c && o.bknee_c <= 0.5f)' in CPP
    assert 'logf("--blue-knee wants K,C"); return false;' in CPP
    k, c = native.GOGGLES3_BLUE_KNEE
    assert 0 < k < c <= 0.5
    assert 'if (o.synthetic && (o.bknee_k != 0 || o.bknee_c != 0)) {' in CPP
    assert 'logf("--synthetic takes no --blue-knee"); ok = false;' in CPP


def test_a_session_passes_the_knee_on_only_when_asked(monkeypatch, tmp_path):
    monkeypatch.delenv(native.BLUE_KNEE_ENV, raising=False)
    monkeypatch.delenv(native.RED_KNEE_ENV, raising=False)
    _r, _g, _helper, seen, _lines = run_session(monkeypatch, tmp_path / 'a', life_s=1.0)
    assert seen['native_opts']['blue_knee'] == '' and seen['native_opts']['red_knee'] == ''
    monkeypatch.setenv(native.BLUE_KNEE_ENV, 'on')
    _r, _g, _helper, seen, _lines = run_session(monkeypatch, tmp_path / 'b', life_s=1.0)
    assert seen['native_opts']['blue_knee'] == GOGGLES3 and seen['native_opts']['red_knee'] == ''


def _line(var, part):
    """The shader's knee on one chroma part as a Python function of (x, K, C), from its source line."""
    m = re.search(r'if \(%s\.x < 0\.5 && cbcr\.%s > %s\.x\) cbcr\.%s = (.*?);' % (var, part, var, part), CHROMA)
    assert m, CHROMA
    src = m.group(1).replace(var + '.x', 'k').replace(var + '.y', 'c').replace('cbcr.' + part, 'x')
    tree = ast.parse(src, mode='eval')
    ops = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}

    def value(node, names):          # + - * /, numbers and k, c, x only: anything else fails the test
        if isinstance(node, ast.Expression):
            return value(node.body, names)
        if isinstance(node, ast.BinOp) and type(node.op) in ops:
            return ops[type(node.op)](value(node.left, names), value(node.right, names))
        if isinstance(node, ast.Constant) and isinstance(node.value, float):
            return node.value
        if isinstance(node, ast.Name) and node.id in names:
            return names[node.id]
        raise AssertionError('not in the knee: %s' % ast.dump(node))

    return lambda x, k, c: value(tree, {'x': x, 'k': k, 'c': c}) if k < 0.5 and x > k else x


def test_the_blue_knee_presses_only_cb_and_the_red_knee_only_cr():
    assert 'float2 cbcr = float2((c.b - y) / 1.8556, (c.r - y) / 1.5748);' in CHROMA    # x = Cb, y = Cr
    assert CHROMA.rstrip().endswith('return (128.0 + 224.0 * cbcr) / 255.0;')
    assert len(re.findall(r'cbcr\.x =', CHROMA)) == 1 and len(re.findall(r'cbcr\.y =', CHROMA)) == 1
    blue, red = _line('bknee', 'x'), _line('knee', 'y')
    for knee in (blue, red):
        for k, c in ((0.25, 0.29), (0.25, 0.33), (0.2, 0.4)):
            assert abs(knee(0.5, k, c) - c) < 1e-12
            assert abs(knee(k + 1e-9, k, c) - k) < 1e-6
            for x in (-0.5, -0.2, 0.0, 0.1, k):
                assert knee(x, k, c) == x
            steps = [knee(k + i * (0.5 - k) / 20, k, c) for i in range(21)]
            assert all(b > a for a, b in zip(steps, steps[1:]))
    assert re.search(r'float2 bknee;', SHADERS)
    assert 'bknee ? bknee_k : 0.5f, bknee ? bknee_c : 0.5f };' in CPP      # off: K = C = 0.5


def _out(rgb, red=None, blue=None):
    """RGB 0..255 a BT.709 limited-range decoder makes of this colour after the shader's knees."""
    kr, kb = 0.2126, 0.0722
    r, g, b = (v / 255 for v in rgb)
    y = kr * r + (1 - kr - kb) * g + kb * b
    cb, cr = (b - y) / 1.8556, (r - y) / 1.5748
    if blue:
        cb = _line('bknee', 'x')(cb, *blue)
    if red:
        cr = _line('knee', 'y')(cr, *red)
    r, b = y + 1.5748 * cr, y + 1.8556 * cb
    g = (y - kr * r - kb * b) / (1 - kr - kb)
    return tuple(round(255 * v) for v in (r, g, b))


def test_pure_blue_goes_out_as_about_0_10_156_and_grey_green_yellow_stay():
    red, blue = native.GOGGLES3_RED_KNEE, native.GOGGLES3_BLUE_KNEE
    assert _out((0, 0, 255), red, blue) == (0, 10, 156)
    assert 'pure blue (0,0,255) as about (0,10,156)' in README
    for rgb in ((128, 128, 128), (255, 255, 255), (0, 255, 0), (255, 255, 0), (0, 255, 255), (255, 191, 153)):
        assert _out(rgb, red, blue) == rgb, rgb          # no Cb or Cr above 0.15: as they were
    # magenta has both: both knees act, and it keeps its steps
    tops = [_out((v, 0, v), red, blue) for v in range(128, 256, 16)]
    assert all(b[0] > a[0] and b[2] > a[2] for a, b in zip(tops, tops[1:]))


def test_the_video_processor_route_and_the_start_line_name_the_knee():
    assert '--blue-knee %g,%g is not applied: the video processor converts the colours' in CPP
    assert '", blue knee %g,%g"' in CPP
    assert 'o.knee_k, o.knee_c,\n                                     o.bknee_k, o.bknee_c))' in CPP


def test_usage_and_readme_name_the_option_and_the_switch():
    assert '| `--blue-knee K,C` |' in README
    assert '%' + native.BLUE_KNEE_ENV + '%' in README
    assert '`' + GOGGLES3 + '`' in README
