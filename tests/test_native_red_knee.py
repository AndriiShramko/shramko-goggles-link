"""The native helper's `--red-knee` for strong red on Goggles 3 (#199), off unless a tester asks for it.

No GPU and no helper build here: the helper's command line, the tester's switch $SHRAMKO_NATIVE_RED_KNEE, a session
with the fake helper, and facts of the helper's source that CI cannot ask a build for: the knee of its shader (run
here in Python on the numbers it is given), the limits it refuses, and its constant buffer.
What the knee does in the goggles was read blind on one pair (windows-native/README.md, Strong red and blue).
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
GOGGLES3 = '%g,%g' % native.GOGGLES3_RED_KNEE
SHADERS = CPP[CPP.index('static const char *kShaders = R"('):]
SHADERS = SHADERS[:SHADERS.index(')";')]


def test_the_command_names_the_knee_only_when_given():
    plain = native.native_command('h.exe', 0, 100, 40, 1, control=True, chroma_shift='2.25,0.5')
    assert '--red-knee' not in plain
    cmd = native.native_command('h.exe', 0, 100, 40, 1, control=True, chroma_shift='2.25,0.5', red_knee='0.25,0.33')
    at = cmd.index('--red-knee')
    assert cmd.count('--red-knee') == 1 and cmd[at + 1] == '0.25,0.33'
    assert cmd[:at] + cmd[at + 2:] == plain              # nothing else changes
    via = ep_pc.encoder_command('ffmpeg', 'desktop', 100, 40, 0, 1, capture=native.NATIVE,
                                native_opts=dict(control=True, chroma_shift='2.25,0.5', red_knee='0.25,0.33'))
    base = ep_pc.encoder_command('ffmpeg', 'desktop', 100, 40, 0, 1, capture=native.NATIVE,
                                 native_opts=dict(control=True, chroma_shift='2.25,0.5'))
    at = via.index('--red-knee')
    assert via[at + 1] == '0.25,0.33' and via[:at] + via[at + 2:] == base     # the session's command, plus the knee


def test_it_is_off_unless_the_switch_turns_it_on():
    env = native.RED_KNEE_ENV
    assert GOGGLES3 == '0.15,0.29'
    for off in (None, '', 'off', 'OFF', 'no', '0', '0,0'):
        assert native.red_knee('goggles3', env={} if off is None else {env: off}) == '', off
    for on in ('on', 'ON', ' on ', 'yes', '1'):
        assert native.red_knee('goggles3', env={env: on}) == GOGGLES3, on
    assert native.red_knee('goggles3', env={env: '0.15,0.33'}) == '0.15,0.33'
    assert native.red_knee('goggles3', env={env: ' 0.2 , 0.4 '}) == '0.2,0.4'
    assert native.red_knee('goggles3', env={env: '0.25,0.5'}) == '0.25,0.5'
    # a typing mistake does not stop a session and is not passed on: no knee
    for bad in ('abc', '0.25', '1,2,3', '0.33,0.25', '0.25,0.25', '0.25,0.6', '-0.1,0.3', 'nan,0.3', 'inf,0.3',
                '0.25;0.33'):
        assert native.red_knee('goggles3', env={env: bad}) == '', bad


def test_only_a_measured_model_has_numbers_for_on():
    env = native.RED_KNEE_ENV
    assert native.RED_KNEES == {'goggles3': native.GOGGLES3_RED_KNEE}       # one pair, one firmware so far
    for other in ('n3', 'goggles2', 'integra', ''):
        assert native.red_knee(other, env={}) == '', other
        assert native.red_knee(other, env={env: 'on'}) == '', other
        assert native.red_knee(other, env={env: '0.25,0.33'}) == '0.25,0.33', other   # a tester can still try numbers


def test_the_helper_refuses_only_what_the_sender_never_sends():
    assert 'float knee_k = 0, knee_c = 0;' in CPP             # the helper alone has no knee
    assert '!(o.knee_k > 0 && o.knee_k < o.knee_c && o.knee_c <= 0.5f)' in CPP
    k, c = native.GOGGLES3_RED_KNEE
    assert 0 < k < c <= 0.5
    # a synthetic run makes its pictures as NV12, so it would not use a knee: refused, not ignored
    assert 'if (o.synthetic && (o.knee_k != 0 || o.knee_c != 0)) {' in CPP
    assert 'logf("--synthetic takes no --red-knee"); ok = false;' in CPP


def test_a_session_passes_the_knee_on_only_when_asked(monkeypatch, tmp_path):
    monkeypatch.delenv(native.RED_KNEE_ENV, raising=False)
    _r, _g, _helper, seen, _lines = run_session(monkeypatch, tmp_path / 'a', life_s=1.0)
    assert seen['native_opts']['red_knee'] == ''
    monkeypatch.setenv(native.RED_KNEE_ENV, 'on')
    _r, _g, _helper, seen, _lines = run_session(monkeypatch, tmp_path / 'b', life_s=1.0)
    assert seen['native_opts']['red_knee'] == GOGGLES3


def _knee():
    """The shader's knee as a Python function of (cr, K, C), from its source line."""
    chroma = re.search(r'float2 ps_chroma\(V i\) : SV_Target \{(.*?)\n\}', SHADERS, re.S).group(1)
    m = re.search(r'if \(knee\.x < 0\.5 && cbcr\.y > knee\.x\) cbcr\.y = (.*?);', chroma)
    assert m, chroma
    tree = ast.parse(m.group(1).replace('knee.x', 'k').replace('knee.y', 'c').replace('cbcr.y', 'cr'), mode='eval')
    ops = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}

    def value(node, names):          # + - * /, numbers and k, c, cr only: anything else fails the test
        if isinstance(node, ast.Expression):
            return value(node.body, names)
        if isinstance(node, ast.BinOp) and type(node.op) in ops:
            return ops[type(node.op)](value(node.left, names), value(node.right, names))
        if isinstance(node, ast.Constant) and isinstance(node.value, float):
            return node.value
        if isinstance(node, ast.Name) and node.id in names:
            return names[node.id]
        raise AssertionError('not in the knee: %s' % ast.dump(node))

    def knee(cr, k, c):
        return value(tree, {'cr': cr, 'k': k, 'c': c}) if k < 0.5 and cr > k else cr
    return knee


def test_the_knee_presses_only_cr_above_k_and_puts_pure_red_at_c():
    chroma = re.search(r'float2 ps_chroma\(V i\) : SV_Target \{(.*?)\n\}', SHADERS, re.S).group(1)
    assert 'float2 cbcr = float2((c.b - y) / 1.8556, (c.r - y) / 1.5748);' in chroma
    assert chroma.rstrip().endswith('return (128.0 + 224.0 * cbcr) / 255.0;')      # Y and Cb are not touched
    knee = _knee()
    for k, c in ((0.25, 0.33), (0.15, 0.33), (0.2, 0.4)):
        assert abs(knee(0.5, k, c) - c) < 1e-12                   # pure red's Cr goes out as C
        assert abs(knee(k + 1e-9, k, c) - k) < 1e-6               # no step at K
        for cr in (-0.5, -0.2, 0.0, 0.1, k):
            assert knee(cr, k, c) == cr                          # green, blue, grey, weak red: as they were
        steps = [knee(k + i * (0.5 - k) / 20, k, c) for i in range(21)]
        assert all(b > a for a, b in zip(steps, steps[1:]))       # every step of strong red stays a step
    # off: the helper gives the shader K = C = 0.5, and nothing changes, also a Cr a rounding above 0.5
    assert 'float c[8] = { (float)w, (float)h, dx, dy, knee ? knee_k : 0.5f, knee ? knee_c : 0.5f,' in CPP
    assert knee(0.5000001, 0.5, 0.5) == 0.5000001


def test_pure_red_goes_out_as_about_171_25_0():
    # BT.709 limited range, as the shader writes it and the goggles read it; the README names the result
    kr, kb = 0.2126, 0.0722
    y = kr
    cb = (0 - y) / 1.8556
    cr = _knee()(0.5, *native.GOGGLES3_RED_KNEE)
    r, b = y + 1.5748 * cr, y + 1.8556 * cb
    g = (y - kr * r - kb * b) / (1 - kr - kb)
    assert tuple(round(255 * v) for v in (r, g, b)) == (171, 25, 0)
    assert 'pure red (255,0,0) goes out as about (171,25,0)' in README


def test_the_shader_constants_fit_their_buffer_and_have_their_own_names():
    # cbuffer members share one name space: a second `pad` stopped the shader from compiling (found on the PC)
    names = []
    for body in re.findall(r'cbuffer \w+ : register\(b\d\) \{(.*?)\};', SHADERS, re.S):
        names += re.findall(r'\b(?:float|float2|float3|float4)\s+(\w+)\s*;', body)
    assert len(names) == len(set(names)), names
    csc = re.search(r'cbuffer Csc : register\(b2\) \{(.*?)\};', SHADERS, re.S).group(1)
    assert re.findall(r'\bfloat2\s+(\w+)\s*;', csc) == ['srcsz', 'coff', 'knee', 'bknee']          # 32 bytes
    made = CPP[CPP.index('CHECK(dev->CreateBuffer(&bd, nullptr, cb_quad.put()), "cb");'):]
    assert made.index('bd.ByteWidth = 32;') < made.index('cb_csc.put()')


def test_the_video_processor_route_says_it_has_no_knee():
    assert '--red-knee %g,%g is not applied: the video processor converts the colours' in CPP
    assert 'if (!cmp.nv12(target, pic_srv, pic_w, pic_h, o.chroma_dx, o.chroma_dy, o.knee_k, o.knee_c,' in CPP
    assert '", red knee %g,%g"' in CPP                         # the start line in the session log


def test_usage_and_readme_name_the_option_and_the_switch():
    assert CPP.count('[--convert auto|shader|vp] [--red-knee K,C] [--blue-knee K,C]') == 2    # header and usage()
    assert '| `--red-knee K,C` |' in README
    assert '%' + native.RED_KNEE_ENV + '%' in README
    assert '### Strong red and blue' in README and '(#strong-red-and-blue)' in README
    assert '`' + GOGGLES3 + '`' in README
