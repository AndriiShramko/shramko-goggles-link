"""The native helper's colour conversion and where it puts the colour samples (`--chroma-shift`).

No GPU and no helper build here: the helper's command line, the tester's switch $SHRAMKO_NATIVE_CHROMA_SHIFT, a
session with the fake helper, and facts of the helper's source that CI cannot ask a build for: the BT.709 numbers
of its shader, and the order of two calls whose mix-up gave a black picture in a live session.
What the conversion does to a picture is measured with the real helper (windows-native/README.md, Colours).
"""
import re
from pathlib import Path

import eyepiece_pc as ep_pc
import native_sender as native
from test_native_sender_win import run_session

ROOT = Path(__file__).resolve().parent.parent
CPP = (ROOT / 'windows-native' / 'sgl-capture-win.cpp').read_text(encoding='utf-8')
README = (ROOT / 'windows-native' / 'README.md').read_text(encoding='utf-8')
GOGGLES3 = '%g,%g' % native.GOGGLES3_CHROMA_SHIFT


def test_the_command_names_the_shift_only_when_given():
    plain = native.native_command('h.exe', 0, 100, 40, 1, control=True)
    assert '--chroma-shift' not in plain                 # the probe and a hand-made command: the plain 4:2:0 position
    cmd = native.native_command('h.exe', 0, 100, 40, 1, control=True, chroma_shift='2.25,0.5')
    at = cmd.index('--chroma-shift')
    assert cmd.count('--chroma-shift') == 1 and cmd[at + 1] == '2.25,0.5'
    assert cmd[:at] + cmd[at + 2:] == plain              # nothing else changes
    via = ep_pc.encoder_command('ffmpeg', 'desktop', 100, 40, 0, 1, capture=native.NATIVE,
                                native_opts=dict(control=True, chroma_shift='2.25,0.5'))
    assert via[1:] == native.native_command('h.exe', 0, 100, 40, 0, control=True, chroma_shift='2.25,0.5',
                                            key_ms=native.NATIVE_KEY_SAFETY_MS)[1:]     # key pictures: #195


def test_the_default_is_the_goggles3_shift_and_the_switch_changes_it():
    env = native.CHROMA_SHIFT_ENV
    assert GOGGLES3 == '2.25,0.5'
    assert native.chroma_shift('goggles3', env={}) == GOGGLES3
    assert native.chroma_shift('goggles3', env={env: ''}) == GOGGLES3
    for off in ('off', 'OFF', 'no', '0', '0,0', ' 0 , 0 '):
        assert native.chroma_shift('goggles3', env={env: off}) == '', off
    assert native.chroma_shift('goggles3', env={env: '3,0'}) == '3,0'
    assert native.chroma_shift('goggles3', env={env: ' 2.5 , 0.5 '}) == '2.5,0.5'
    assert native.chroma_shift('goggles3', env={env: '-1,0.25'}) == '-1,0.25'
    # a typing mistake does not stop a session and is not passed on: the default stays
    for bad in ('abc', '1', '1,2,3', '9,0', '0,-8.5', 'nan,0', '2;0.5'):
        assert native.chroma_shift('goggles3', env={env: bad}) == GOGGLES3, bad


def test_only_a_measured_model_gets_a_shift():
    env = native.CHROMA_SHIFT_ENV
    assert native.CHROMA_SHIFTS == {'goggles3': native.GOGGLES3_CHROMA_SHIFT}      # one pair, one firmware so far
    for other in ('n3', 'goggles2', 'integra', ''):
        assert native.chroma_shift(other, env={}) == '', other
        assert native.chroma_shift(other, env={env: 'abc'}) == '', other           # a mistake gives its default: none
        assert native.chroma_shift(other, env={env: '1.5,0'}) == '1.5,0', other    # a tester can still try numbers


def test_the_helper_refuses_only_what_the_sender_never_sends():
    limit = re.search(r'fabs\(o\.chroma_dx\) <= (\d+) && fabs\(o\.chroma_dy\) <= (\d+)', CPP).groups()
    assert {float(v) for v in limit} == {native.CHROMA_SHIFT_MAX}
    assert all(abs(v) <= native.CHROMA_SHIFT_MAX for v in native.GOGGLES3_CHROMA_SHIFT)
    assert 'float chroma_dx = 0, chroma_dy = 0;' in CPP     # the helper alone stays a plain 4:2:0 encoder


def test_a_session_passes_the_shift_on(monkeypatch, tmp_path):
    monkeypatch.delenv(native.CHROMA_SHIFT_ENV, raising=False)
    _r, _g, _helper, seen, _lines = run_session(monkeypatch, tmp_path / 'a', life_s=1.0)
    assert seen['native_opts']['chroma_shift'] == GOGGLES3
    monkeypatch.setenv(native.CHROMA_SHIFT_ENV, 'off')
    _r, _g, _helper, seen, _lines = run_session(monkeypatch, tmp_path / 'b', life_s=1.0)
    assert seen['native_opts']['chroma_shift'] == ''


def test_the_shader_converts_with_bt709_limited_range():
    luma = re.search(r'float ps_luma\(V i\) : SV_Target \{(.*?)\n\}', CPP, re.S).group(1)
    chroma = re.search(r'float2 ps_chroma\(V i\) : SV_Target \{(.*?)\n\}', CPP, re.S).group(1)
    kr, kg, kb = 0.2126, 0.7152, 0.0722
    assert abs(kr + kg + kb - 1.0) < 1e-9
    for part in (luma, chroma):
        assert 'float3(0.2126, 0.7152, 0.0722)' in part
    assert '16.0 + 219.0 *' in luma and '/ 255.0' in luma
    assert '128.0 + 224.0 *' in chroma and '/ 255.0' in chroma
    assert '(c.b - y) / 1.8556' in chroma and '(c.r - y) / 1.5748' in chroma
    assert abs(2 * (1 - kb) - 1.8556) < 1e-9 and abs(2 * (1 - kr) - 1.5748) < 1e-9
    # the stream says what the shader does
    assert 'NV_ENC_VUI_MATRIX_COEFFS_BT709' in CPP and 'MFVideoTransferMatrix_BT709' in CPP


def test_a_colour_sample_is_taken_from_where_the_display_draws_it():
    chroma = re.search(r'float2 ps_chroma\(V i\) : SV_Target \{(.*?)\n\}', CPP, re.S).group(1)
    # H.264's place of sample (cx, cy) is x = 2cx + 0.5, y = 2cy + 1; the display's shift goes off it
    assert 'float2(2.0 * floor(i.pos.x) + 0.5, 2.0 * floor(i.pos.y) + 1.0) - coff' in chroma
    assert chroma.count('src.SampleLevel(lin, (m + float2(') == 4       # a 2 x 2 pixel footprint


def test_the_picture_is_bound_after_the_render_target():
    # Live on Goggles 3, 2026-12-06: with the mouse pointer on screen the picture was black. The composed picture
    # was still the render target of the cursor draw when it was bound as the shader's input, and D3D11 binds
    # nothing then. A full-screen test picture hides the pointer, so the test sessions had not shown it.
    body = CPP[CPP.index('    bool nv12(ID3D11Texture2D *out'):]
    body = body[:body.index('\n    }\n')]
    assert body.index('target(pl->y, w, h);') < body.index('ctx->PSSetShaderResources(0, 1, &bgra);')
    assert body.rstrip().endswith('return true;')
    assert 'ctx->OMSetRenderTargets(1, &no_rt, nullptr);' in body       # the encoder reads the texture next


def test_without_the_shader_the_video_processor_converts_as_before():
    # an adapter that gives no views of the NV12 planes keeps the route of #160; --convert vp asks for it
    assert 'if (o.convert != "auto" && o.convert != "shader" && o.convert != "vp")' in CPP
    main = CPP[CPP.index('    bool shader = o.convert != "vp";'):]
    main = main[:main.index('// ---- encoder')]
    assert 'if (shader && !(cmp.views(nv12[0]) && cmp.views(nv12[1]))) {' in main
    assert 'if (o.convert == "shader") die(' in main and 'shader = false;' in main
    assert 'cvt.init(dev, ctx, comp, comp_w, comp_h, pic_w, pic_h, true);' in main        # NV12 out, BT.709
    assert 'is not applied: the video processor cannot place a colour sample' in main
    assert 'DXGI_COLOR_SPACE_YCBCR_STUDIO_G22_LEFT_P709' in CPP
    loop = CPP[CPP.index('            if (!shader) {'):]
    assert loop.index('if (!cvt.convert(target))') < loop.index('if (!cmp.nv12(target, pic_srv')


def test_usage_and_readme_name_the_option_and_the_switch():
    assert CPP.count('[--chroma-shift X,Y] [--convert auto|shader|vp]') == 2   # the header comment and usage()
    assert '| `--convert auto\\|shader\\|vp` |' in README
    assert '| `--chroma-shift X,Y` |' in README
    assert '%' + native.CHROMA_SHIFT_ENV + '%' in README
    assert GOGGLES3.replace(',', ' px and ') + ' px' in README           # "2.25 px and 0.5 px": one number, two places
