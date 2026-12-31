"""B-142 (#199): the installer carries FFmpeg twice, and only the Goggles 3 no-copy chain starts our changed copy.

orchestrator/ffmpeg_copy.py says which file a command starts and which colour matrix it gives; packaging/ffmpeg_bt709.py makes
the copy at every build from the pinned file; both hashes and the licence notice are in packaging/licenses/ffmpeg-SOURCE.txt.
A file of zeros of FFmpeg's size with the one constant in its place stands in for the real 110 MB program.
"""
import ast
import hashlib
import importlib.util
import os
import re
import shutil
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
for part in ('eyepiece-pc', 'orchestrator', 'tests'):
    sys.path.insert(0, str(ROOT / part))
import bridge_goggles2 as bridge  # noqa: E402
import eyepiece_pc as e  # noqa: E402
import ffmpeg_copy as fc  # noqa: E402
import n3_encode  # noqa: E402
import test_bridge_161_f1c as f1c  # noqa: E402
import test_integra_native as integra  # noqa: E402
import test_u164_vbv_default as sender  # noqa: E402

SPEC = ROOT / 'packaging' / 'ShramkoGogglesLink-Setup.spec'
STOCK_SHA = 'ed8f66cb877087a96f5bbb40a2944f0e764f2ad8870d5cb647360d912e62bc07'
OURS_SHA = '94a4a0af4d85a9c92d4c853e08ecde0b4d66b2c18dabb57d9ba6f4e60e6be497'


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _file(path, constant):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'wb') as f:
        f.truncate(fc.SIZE)
        f.seek(fc.OFFSET)
        f.write(constant)
    return path


@pytest.fixture(scope='module')
def tree(tmp_path_factory):
    """A bundle (ffmpeg.exe, bt709/ffmpeg.exe) and a repo with the build's files that pin these stand-ins."""
    top = tmp_path_factory.mktemp('ffcopy')
    t = types.SimpleNamespace(bundle=top / 'bundle', repo=top / 'repo')
    t.stock = _file(t.bundle / 'ffmpeg.exe', fc.PUBLISHED)
    t.ours = _file(t.bundle / 'bt709' / 'ffmpeg.exe', fc.CHANGED)
    t.stock_sha, t.ours_sha = _sha(t.stock), _sha(t.ours)
    t.made = t.repo / 'installer-out' / 'ffmpeg-bt709' / 'ffmpeg.exe'
    for name in ('packaging/ffmpeg_pin.py', 'packaging/ffmpeg_bt709.py', 'orchestrator/ffmpeg_copy.py', 'orchestrator/_paths.py'):
        (t.repo / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / name, t.repo / name)
    t.pin = t.repo / 'packaging' / 'licenses' / 'ffmpeg-SOURCE.txt'
    t.pin.parent.mkdir()
    yield t
    shutil.rmtree(top, ignore_errors=True)            # 330 MB


def pins(tree, stock=None, ours=None):
    tree.pin.write_text('SHA-256 of ffmpeg.exe: %s\nSHA-256 of bt709/ffmpeg.exe: %s\n'
                        % (stock or tree.stock_sha, ours or tree.ours_sha), encoding='utf-8')


@pytest.fixture
def packaged(tree, monkeypatch):
    monkeypatch.delenv(fc.SWITCH_ENV, raising=False)
    monkeypatch.delenv('SHRAMKO_FFMPEG', raising=False)
    monkeypatch.setattr(sys, 'frozen', True, raising=False)
    monkeypatch.setattr(sys, '_MEIPASS', str(tree.bundle), raising=False)
    monkeypatch.setattr(fc, 'MADE_FROM', {})
    return tree


@pytest.fixture
def source_run(tree, monkeypatch):
    monkeypatch.delenv(fc.SWITCH_ENV, raising=False)
    monkeypatch.setattr(fc._paths, '_REPO_ROOT', str(tree.repo))
    monkeypatch.setattr(fc, 'MADE_FROM', {})
    monkeypatch.setattr(fc, '_HASH_OK', {})
    pins(tree)
    tree.made.parent.mkdir(parents=True, exist_ok=True)
    yield tree
    if tree.made.exists():
        tree.made.unlink()


def g3(ffmpeg, **kw):
    return e.encoder_command(str(ffmpeg), 'desktop', 60, 40, 0, 1, **{'encoder': 'h264_nvenc', 'capture': 'ddagrab', **kw})


NO_COPY = dict(gpu_path=True, native=True)


# ---- which file is which ----------------------------------------------------------------------------------------------

def test_a_file_is_known_by_its_size_and_the_constant(tree, tmp_path):
    small = tmp_path / 'ffmpeg.exe'
    small.write_bytes(fc.PUBLISHED)
    got = [fc.kind(p) for p in (tree.stock, tree.ours, small, tmp_path / 'none.exe', 'ffmpeg', None)]
    assert got == [fc.STOCK, fc.OURS, fc.OTHER, fc.OTHER, fc.OTHER, fc.OTHER]


# ---- the packaged program -------------------------------------------------------------------------------------------

def test_the_no_copy_chain_starts_our_copy_and_every_other_chain_the_published_one(packaged):
    stock, ours = str(packaged.stock), str(packaged.ours)
    plain = g3('another', **NO_COPY)
    assert g3(stock, **NO_COPY) == [ours] + plain[1:]          # only the program differs, not one argument
    for kw in ({}, dict(gpu_path=True), dict(encoder='libx264'), dict(encoder='h264_qsv', gpu_path=True),
               dict(encoder='h264_amf', gpu_path=True, native=True), dict(capture='gdigrab')):
        assert g3(stock, **kw)[0] == stock, kw


def test_the_switch_and_ones_own_ffmpeg_keep_the_published_behaviour(packaged, monkeypatch, tmp_path):
    own = tmp_path / 'own.exe'
    own.write_bytes(b'another build')
    assert g3(own, **NO_COPY)[0] == str(own)
    monkeypatch.setenv(fc.SWITCH_ENV, '0')
    cmd = g3(packaged.stock, **NO_COPY)
    assert cmd[0] == str(packaged.stock)
    assert fc.log_line(cmd, goggles3=True).endswith('Our copy with BT.709 is switched off (SHRAMKO_BT709=0)')


def test_without_the_copy_in_the_package_the_published_one_runs_and_the_log_says_it(packaged, monkeypatch, tmp_path):
    monkeypatch.setattr(sys, '_MEIPASS', str(tmp_path))
    cmd = g3(packaged.stock, **NO_COPY)
    assert cmd[0] == str(packaged.stock)
    line = fc.log_line(cmd, goggles3=True)
    assert line.startswith('colours: BT.601 (the graphics card converts); FFmpeg: 9.1 as published')
    assert line.endswith('our copy of FFmpeg with BT.709 is not used')


@pytest.fixture
def start_test(packaged, monkeypatch):
    """The start test of the no-copy chain. The stand-in of our copy is a file of zeros, so the system itself refuses to start it;
    the published file answers with `published`: an ffmpeg result, or an error to raise."""
    monkeypatch.setattr(fc, 'REFUSED', set(), raising=False)
    monkeypatch.setattr(fc, 'MADE_FROM', {})
    monkeypatch.setattr(e, '_NATIVE_OK', {})
    monkeypatch.setattr(e, 'native_fits', lambda *a: True)
    monkeypatch.setattr(e, 'checked_test', lambda cmd, r: (r, ''))
    really, started = e.subprocess.run, []
    s = types.SimpleNamespace(started=started, stock=str(packaged.stock), ours=str(packaged.ours), published=types.SimpleNamespace(
        returncode=0, stdout=b'', stderr=b'Opened dxgi output 0 with dimensions 1920x1080'))

    def run(cmd, **kw):
        started.append(list(cmd))
        if cmd[0] == s.ours:
            return really(cmd, **kw)
        if isinstance(s.published, Exception):
            raise s.published
        return s.published
    monkeypatch.setattr(e.subprocess, 'run', run)
    s.probe = lambda: e.probe_gpu_path(s.stock, 'h264_nvenc', 60, 0)
    return s


def test_a_copy_that_cannot_be_started_keeps_the_chain_with_the_published_file(start_test):
    """1.10.4: a virus scanner or Windows refuses our copy. The person keeps the no-copy chain of 1.10.3, not a slower one."""
    before = g3(start_test.stock, **NO_COPY)
    assert before[0] == start_test.ours
    ok, why = start_test.probe()
    assert ok and why.startswith('no resize'), why
    assert [c[0] for c in start_test.started] == [start_test.ours, start_test.stock]
    assert start_test.started[0][1:] == start_test.started[1][1:]        # the same test, only the program differs
    assert e._NATIVE_OK == {e._native_key('h264_nvenc', 0): True}         # so the session takes the no-copy chain
    cmd = g3(start_test.stock, **NO_COPY)
    assert cmd == [start_test.stock] + before[1:]
    assert fc.log_line(cmd, goggles3=True) == (
        'colours: BT.601 (the graphics card converts); FFmpeg: 9.1 as published (gyan.dev essentials). Green looks darker in '
        'Goggles 3 like this: our copy of FFmpeg with BT.709 is not used')
    assert start_test.probe()[0] and [c[0] for c in start_test.started[2:]] == [start_test.stock]      # not asked again


def test_when_the_published_file_does_not_start_either_the_test_ends_with_its_reason(start_test):
    start_test.published = OSError('the published one too')
    ok, why = start_test.probe()
    assert not ok and 'the published one too' in why
    assert [c[0] for c in start_test.started][:2] == [start_test.ours, start_test.stock] and len(start_test.started) <= 3


def test_a_test_result_kept_for_the_copy_is_found_by_the_name_the_program_uses(packaged, monkeypatch):
    """Issue #300's answer is kept per ffmpeg; the no-copy chain runs another file than encoder_command is asked with."""
    monkeypatch.setattr(e, 'NVENC_REFS0', {})
    monkeypatch.setattr(e, '_NVENC_REFS_SAID', [])
    monkeypatch.setattr(e.subprocess, 'run', lambda *a, **k: (_ for _ in ()).throw(OSError('no')))
    cmd = g3(packaged.stock, **NO_COPY)
    assert cmd[cmd.index('-refs') + 1] == '1'
    e.nvenc_refs_retry(cmd, types.SimpleNamespace(returncode=1, stderr=e.NVENC_REFS_ERROR.encode()))
    assert e.NVENC_REFS0 == {str(packaged.stock): ''}


# ---- Goggles 2 and Integra: as before ---------------------------------------------------------------------------------

@pytest.mark.parametrize('chain', ['no copy (the flag)', 'gfxcapture'])
def test_goggles_2_and_integra_stay_with_the_published_ffmpeg_and_its_matrix(packaged, monkeypatch, chain):
    monkeypatch.delenv('GOGGLES_FFMPEG', raising=False)
    ff = bridge.find_ffmpeg()
    assert Path(ff) == packaged.stock
    raw = integra.CMDS[0] if chain.startswith('no') else integra.CMDS[3]
    raw = [ff] + [c.replace('hwdownload,format=bgra,', '') if chain == 'gfxcapture' else c for c in raw[1:]]
    if chain == 'gfxcapture':                    # goggles-bridge hands gfxcapture's RGB to NVENC as it is
        raw[raw.index('-vf') + 1] = 'fps=100'
    cmd = bridge.bridge_command(raw, f1c.fake_settings('d', ff), 'new', chain.startswith('no'))
    assert cmd[0] == ff and fc.rgb_to_nvenc(cmd)
    assert fc.log_line(cmd) == ('colours: BT.601 (the graphics card converts); FFmpeg: 9.1 as published (gyan.dev essentials)')


# ---- from source ------------------------------------------------------------------------------------------------------

def test_from_source_only_the_copy_with_the_pinned_hash_is_used(source_run):
    stock = str(source_run.stock)
    assert g3(stock, **NO_COPY)[0] == stock
    line = fc.log_line(g3(stock, **NO_COPY), goggles3=True)
    assert line.endswith('is not used; it is made by: python packaging/ffmpeg_bt709.py')
    shutil.copy(source_run.ours, source_run.made)
    assert g3(stock, **NO_COPY)[0] == str(source_run.made)
    with open(source_run.made, 'r+b') as f:            # the constant is right, another byte is not: a file that lay around
        f.seek(100)
        f.write(b'x')
    os.utime(source_run.made, ns=(1, 1))
    assert fc.kind(source_run.made) == fc.OURS and g3(stock, **NO_COPY)[0] == stock


# ---- the build --------------------------------------------------------------------------------------------------------

def run_spec_head(tree, monkeypatch):
    """The spec's own lines that choose the two files, as PyInstaller runs them, in the stand-in repo."""
    monkeypatch.setenv('SHRAMKO_FFMPEG', str(tree.stock))
    monkeypatch.setattr(sys, 'path', list(sys.path))
    text = SPEC.read_text(encoding='utf-8')
    head = text[text.index('ROOT = '):text.index('_py_spec = ')]
    scope = {'SPECPATH': str(tree.repo / 'packaging'), 'os': os, 'importlib': importlib}
    exec(compile(head, str(SPEC), 'exec'), scope)  # noqa: S102 - our own spec, the lines before Analysis
    return scope


def test_the_build_makes_the_copy_anew_and_bundles_it(source_run, monkeypatch):
    source_run.made.write_bytes(b'an old copy that lay around')
    scope = run_spec_head(source_run, monkeypatch)
    assert Path(scope['FFMPEG_BT709']) == source_run.made and _sha(source_run.made) == source_run.ours_sha
    assert _sha(source_run.stock) == source_run.stock_sha
    tree = ast.parse(SPEC.read_text(encoding='utf-8'))
    call = next(n for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, 'id', '') == 'Analysis')
    binaries = ast.unparse(next(k.value for k in call.keywords if k.arg == 'binaries'))
    assert "(FFMPEG, '.')" in binaries and "(FFMPEG_BT709, 'bt709')" in binaries
    assert fc.IN_BUNDLE == 'bt709/' + source_run.made.name


@pytest.mark.parametrize('wrong', ['stock', 'ours'])
def test_the_build_stops_when_the_source_or_the_result_has_another_hash(source_run, monkeypatch, wrong):
    pins(source_run, **{wrong: '0' * 64})
    with pytest.raises(SystemExit) as stop:
        run_spec_head(source_run, monkeypatch)
    assert '0' * 64 in str(stop.value.code) and not source_run.made.exists()


def test_the_build_stops_without_the_line_of_the_copy(source_run, monkeypatch):
    source_run.pin.write_text('SHA-256 of ffmpeg.exe: %s\n' % source_run.stock_sha, encoding='utf-8')
    with pytest.raises(SystemExit, match='SHA-256 of bt709/ffmpeg.exe:'):
        run_spec_head(source_run, monkeypatch)


# ---- the pins and the licence notice ------------------------------------------------------------------------------------

def test_both_hashes_and_the_notice_of_the_change_are_in_the_package():
    text = (ROOT / fc.PIN_FILE).read_text(encoding='utf-8')
    assert re.findall(r'^SHA-256 of ffmpeg\.exe: (\w+)$', text, re.M) == [STOCK_SHA] and fc.PIN.findall(text) == [OURS_SHA]
    for need in ('Modified by the Shramko Goggles Link project on 2026-12-31', 'libavcodec/nvenc.c,\nline 1170',
                 'https://ffmpeg.org/releases/ffmpeg-9.1.tar.xz', 'packaging/ffmpeg_bt709.patch',
                 'to_nv_color_matrix(AVCOL_SPC_BT470BG)', 'to_nv_color_matrix(AVCOL_SPC_BT709)'):
        assert need in text, need
    assert 'offset 0x%x of ffmpeg.exe is 1 instead of 5' % (fc.OFFSET + 6) in text and 'Size: %d bytes' % fc.SIZE in text
    for name in ('THIRD_PARTY.md', 'NOTICE', 'packaging/licenses/THIRD_PARTY.md', 'packaging/licenses/NOTICE.txt'):
        body = (ROOT / name).read_text(encoding='utf-8')
        assert 'bt709/ffmpeg.exe' in body and '2026-12-31' in body and 'line 1170' in body, name


def test_the_source_patch_is_the_same_change_and_lies_in_the_package_too():
    patch = (ROOT / 'packaging' / 'ffmpeg_bt709.patch').read_text(encoding='utf-8')
    assert patch == (ROOT / 'packaging' / 'licenses' / 'ffmpeg_bt709.patch').read_text(encoding='utf-8')
    changed = [ln for ln in patch.splitlines() if re.match(r'[-+](?![-+])', ln)]
    assert changed == ['-        vui->colourMatrix = to_nv_color_matrix(AVCOL_SPC_BT470BG);',
                       '+        vui->colourMatrix = to_nv_color_matrix(AVCOL_SPC_BT709);']


# ---- the log line of each start -----------------------------------------------------------------------------------------

def test_the_matrix_of_each_chain(packaged):
    stock = packaged.stock
    assert fc.log_line(g3(stock, **NO_COPY), goggles3=True) == (
        'colours: BT.709 (the graphics card converts); FFmpeg: 9.1, our copy that converts RGB with BT.709')
    assert fc.matrix(g3(stock)) == fc.matrix(g3(stock, capture='gdigrab')) == 'BT.709'
    assert fc.matrix(['ff', '-vf', 'scale=1920:1080,format=nv12', '-c:v', 'h264_nvenc']).startswith('BT.601')
    assert fc.matrix(g3('unknown-build', **NO_COPY)).endswith('not checked with this FFmpeg)')
    assert 'our copy with BT.709 is there' in fc.check_line(stock) and fc.check_line('ff.exe') == ''


def test_the_goggles_3_session_logs_it_once(monkeypatch):
    real = e.encoder_command
    monkeypatch.setitem(sys.modules, 'autotune', sender.fake_autotune(sender._StepTo50(100, 50, after_s=1.0)))
    monkeypatch.setattr(e, 'find_ffmpeg', lambda *a: 'ffmpeg')
    monkeypatch.setattr(e, 'working_pipelines', lambda *a, **k: iter([('ddagrab', 'h264_nvenc')]))
    starts = []

    def command(*a, **k):
        starts.append(real(*a, **k))
        return [sys.executable, '-c', sender.FAKE, str(a[2]), '1.5' if a[2] == 50 else '12']
    monkeypatch.setattr(e, 'encoder_command', command)
    rx, lines = sender.Receiver(), []
    e.run(types.SimpleNamespace(source='test', mbit=40, display=0, keyframe_seconds=1, frames=1, fps=0, encoder=None,
                                capture=None, ffmpeg=None, framing='annexb', host='127.0.0.1', port=rx.port, headtrack=False,
                                opentrack_port=0, blind_seconds=1e9, on_stats=lines.append, on_goggles_log=lambda s: None,
                                on_picture=lambda *a: None, quiet=True, on_stop=lambda: None), log=lambda s: None)
    rx.stop.set()
    assert len(starts) >= 2
    assert [ln for ln in lines if ln.startswith('colours: ')] == ['colours: not named by the program; FFmpeg: another build']


@pytest.mark.parametrize('starts', [1, 2])
def test_the_bridge_session_logs_it_at_each_start(packaged, tmp_path, monkeypatch, starts):
    import test_bridge_identity_first as first
    monkeypatch.delenv('GOGGLES_FFMPEG', raising=False)
    real_up, started = first.f1.fake_up, []

    def fake_up(run, built):
        def engine(en):
            run(en)
            for _ in range(starts):
                cmd = up.engine.encoder_command(en.settings)
                started.append([str(packaged.stock)] + list(cmd[1:]))
                en.kw['process_factory'](started[-1])
        up = real_up(engine, built)
        return up
    monkeypatch.setattr(first.f1, 'fake_up', fake_up)
    rig = first.Rig(monkeypatch, tmp_path / 'logs')
    rig.run('E3T ZV901 AC SIM', real=True)
    said = [ln for ln in rig.logged if ln.startswith('bridge path: colours: ')]
    assert len(started) == starts and said == ['bridge path: ' + fc.log_line(started[0])] * starts
    assert 'FFmpeg: 9.1 as published' in said[0] and 'BT.601' in said[0]


def test_the_n3_encoder_test_logs_it(monkeypatch):
    monkeypatch.setattr(n3_encode, 'probe_card', lambda *a: (True, ''))
    monkeypatch.setattr(n3_encode, 'probe_screen', lambda *a, **k: (True, ''))
    lines = []
    assert n3_encode.detect(lambda: 'ff', only='qsv-sys', log=lines.append) == (['qsv-sys'], {})
    assert lines == ['[n3] encoder test: qsv-sys works', '[n3] colours: BT.709; FFmpeg: another build']
