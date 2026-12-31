"""B-142 (#199): the program makes its own copy of FFmpeg for Goggles 3, and only their no-copy chain on NVIDIA starts it.

orchestrator/ffmpeg_copy.py makes the copy on the person's PC before the picture starts and says which file a command starts and
which colour matrix it gives. Whatever goes wrong, the published file runs the same chain, as in 1.10.3.
A file of zeros of FFmpeg's size with the one constant in its place stands in for the real 110 MB program.
"""
import ast
import hashlib
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
for part in ('eyepiece-pc', 'orchestrator', 'tests'):
    sys.path.insert(0, str(ROOT / part))
import bridge_goggles2 as bridge  # noqa: E402
import eyepiece_pc as e  # noqa: E402
import feedback  # noqa: E402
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
    """An unpack folder with the published ffmpeg.exe, and elsewhere a file as our copy must be."""
    top = tmp_path_factory.mktemp('ffcopy')
    t = types.SimpleNamespace(bundle=top / 'bundle', repo=top / 'repo')
    t.stock = _file(t.bundle / 'ffmpeg.exe', fc.PUBLISHED)
    t.right = _file(top / 'right.exe', fc.CHANGED)
    t.stock_sha, t.right_sha = _sha(t.stock), _sha(t.right)
    t.ours = t.bundle / 'bt709' / 'ffmpeg.exe'
    t.made = t.repo / 'installer-out' / 'ffmpeg-bt709' / 'ffmpeg.exe'
    yield t
    shutil.rmtree(top, ignore_errors=True)            # 220 MB


@pytest.fixture
def source_run(tree, monkeypatch):
    """The program from source with the stand-in as its ffmpeg. `launched`: the copies that were started once."""
    for k in (fc.SWITCH_ENV, 'SHRAMKO_FFMPEG', 'GOGGLES_FFMPEG'):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(fc._paths, '_REPO_ROOT', str(tree.repo))
    monkeypatch.setattr(fc, 'COPIES', {})
    monkeypatch.setattr(fc, 'WHY', {})
    monkeypatch.setattr(fc, 'STOCK_SHA256', tree.stock_sha)
    monkeypatch.setattr(fc, 'OURS_SHA256', tree.right_sha)
    tree.launched = []
    monkeypatch.setattr(fc, '_start', tree.launched.append)      # the stand-in is no program
    yield tree
    for made in (tree.ours, tree.made):
        shutil.rmtree(made.parent, ignore_errors=True)


@pytest.fixture
def packaged(source_run, monkeypatch):
    monkeypatch.setattr(sys, 'frozen', True, raising=False)
    monkeypatch.setattr(sys, '_MEIPASS', str(source_run.bundle), raising=False)
    return source_run


def g3(ffmpeg, **kw):
    return e.encoder_command(str(ffmpeg), 'desktop', 60, 40, 0, 1, **{'encoder': 'h264_nvenc', 'capture': 'ddagrab', **kw})


NO_COPY = dict(gpu_path=True, native=True)


# ---- which file is which ----------------------------------------------------------------------------------------------

def test_a_file_is_known_by_its_size_and_the_constant(tree, tmp_path):
    small = tmp_path / 'ffmpeg.exe'
    small.write_bytes(fc.PUBLISHED)
    got = [fc.kind(p) for p in (tree.stock, tree.right, small, tmp_path / 'none.exe', 'ffmpeg', None)]
    assert got == [fc.STOCK, fc.OURS, fc.OTHER, fc.OTHER, fc.OTHER, fc.OTHER]


# ---- the copy is made before the picture, and only for this chain -------------------------------------------------------

def test_the_copy_is_made_in_the_unpack_folder_and_only_the_no_copy_chain_starts_it(packaged):
    stock, ours = str(packaged.stock), str(packaged.ours)
    before = g3(stock, **NO_COPY)
    assert before[0] == stock and not packaged.ours.exists()       # building a command makes nothing
    fc.prepare(stock)
    assert _sha(ours) == packaged.right_sha and _sha(stock) == packaged.stock_sha
    assert os.listdir(packaged.ours.parent) == ['ffmpeg.exe'] and packaged.launched == [ours]
    assert g3(stock, **NO_COPY) == [ours] + before[1:]             # only the program differs, not one argument
    for kw in ({}, dict(gpu_path=True), dict(encoder='libx264'), dict(encoder='h264_qsv', gpu_path=True),
               dict(encoder='h264_amf', gpu_path=True, native=True), dict(capture='gdigrab')):
        assert g3(stock, **kw)[0] == stock, kw
    made = os.stat(ours).st_mtime_ns
    fc.prepare(stock)
    assert os.stat(ours).st_mtime_ns == made and packaged.launched == [ours]      # once per run


@pytest.fixture
def start_test(packaged, monkeypatch):
    """The start test of the graphics card's chains. `published` and `copied` are what the two files answer: a return code, or an
    error to raise. `at_copy`: whether the copy was there when a test ran."""
    monkeypatch.setattr(e, '_NATIVE_OK', {})
    monkeypatch.setattr(e, 'native_fits', lambda encoder, *a, **k: encoder == 'h264_nvenc')
    monkeypatch.setattr(e, 'checked_test', lambda cmd, r: (r, ''))
    s = types.SimpleNamespace(started=[], at_copy=[], stock=str(packaged.stock), ours=str(packaged.ours), published=0, copied=0)

    def run(cmd, **kw):
        s.started.append(list(cmd))
        s.at_copy.append(packaged.ours.exists())
        answer = s.copied if cmd[0] == s.ours else s.published
        if isinstance(answer, Exception):
            raise answer
        return types.SimpleNamespace(returncode=answer, stdout=b'', stderr=b'Opened dxgi output 0 with dimensions 1920x1080')
    monkeypatch.setattr(e.subprocess, 'run', run)
    s.probe = lambda encoder='h264_nvenc': e.probe_gpu_path(s.stock, encoder, 60, 0)
    s.programs = lambda: [c[0] for c in s.started]
    return s


def test_the_copy_is_made_after_the_card_took_the_chain_and_before_the_picture(start_test, packaged):
    ok, why = start_test.probe()
    assert ok and why.startswith('no resize'), why
    assert start_test.programs() == [start_test.stock] and start_test.at_copy == [False]
    assert packaged.ours.exists() and g3(start_test.stock, **NO_COPY)[0] == start_test.ours


@pytest.mark.parametrize('encoder, published', [('h264_nvenc', 1), ('h264_nvenc', OSError('no')), ('h264_qsv', 0)])
def test_other_cards_never_make_it(start_test, packaged, encoder, published):
    start_test.published = published
    start_test.probe(encoder)
    assert start_test.started and not packaged.ours.parent.exists() and fc.COPIES == {}


def test_the_switch_and_ones_own_ffmpeg_make_no_copy(packaged, monkeypatch, tmp_path):
    own = tmp_path / 'own.exe'
    own.write_bytes(b'another build')
    fc.prepare(str(own))
    assert g3(own, **NO_COPY)[0] == str(own)
    monkeypatch.setenv(fc.SWITCH_ENV, '0')
    fc.prepare(str(packaged.stock))
    cmd = g3(packaged.stock, **NO_COPY)
    assert cmd[0] == str(packaged.stock) and not packaged.ours.parent.exists()
    assert fc.log_line(cmd, goggles3=True).endswith('Our copy with BT.709 is switched off (SHRAMKO_BT709=0)')


# ---- whatever goes wrong: the chain of 1.10.3 and one log line that says why -----------------------------------------------

def _raise(error):
    def f(*a, **k):
        raise error
    return f


WRONG = {
    'no room': (lambda m, t: m.setattr(fc.shutil, 'disk_usage', lambda p: types.SimpleNamespace(free=fc.SIZE)), 'no room'),
    'the disk is full after all': (lambda m, t: m.setattr(fc, '_sha256', _raise(OSError(28, 'No space left on device'))), 'No space'),
    'no right to write': (lambda m, t: m.setattr(fc.os, 'makedirs', _raise(PermissionError(13, 'Permission denied'))), 'denied'),
    'ffmpeg.exe is not the published file': (lambda m, t: m.setattr(fc, 'STOCK_SHA256', '0' * 64), 'not the published file'),
    'the copy is not right': (lambda m, t: m.setattr(fc, 'OURS_SHA256', '0' * 64), 'not written right'),
    'a scanner takes it': (lambda m, t: m.setattr(fc.os, 'rename', _raise(PermissionError(13, 'Access is denied'))), 'denied'),
    'it does not start': (lambda m, t: m.setattr(fc, '_start', _raise(OSError(225, 'the file contains a virus'))), 'a virus'),
    'a file lies in its place': (lambda m, t: _file(t.ours, fc.PUBLISHED), 'another file lies in its place'),
}


@pytest.mark.parametrize('wrong', WRONG)
def test_what_goes_wrong_keeps_the_chain_of_1_10_3_and_the_log_says_why(start_test, packaged, monkeypatch, wrong):
    before = g3(start_test.stock, **NO_COPY)
    spoil, why = WRONG[wrong]
    spoil(monkeypatch, packaged)
    lay = os.stat(packaged.ours).st_mtime_ns if packaged.ours.exists() else None
    ok, said = start_test.probe()
    assert ok and said.startswith('no resize'), said       # the picture comes, on the chain of 1.10.3
    cmd = g3(start_test.stock, **NO_COPY)
    assert cmd == before
    line = fc.log_line(cmd, goggles3=True)
    assert line.startswith('colours: BT.601 (the graphics card converts); FFmpeg: 9.1 as published')
    assert 'our copy of FFmpeg with BT.709 is not used (' in line and why in line and '\n' not in line
    left = os.listdir(packaged.ours.parent) if packaged.ours.parent.exists() else []
    assert left == (['ffmpeg.exe'] if lay or wrong == 'it does not start' else [])
    assert lay is None or os.stat(packaged.ours).st_mtime_ns == lay and fc.kind(packaged.ours) == fc.STOCK
    assert start_test.probe()[0] and set(start_test.programs()) == {start_test.stock}      # not tried again


def test_a_slow_pc_does_not_wait_and_the_next_start_has_the_copy(start_test, packaged, monkeypatch):
    held = threading.Event()
    monkeypatch.setattr(fc, 'WAIT_S', .3)
    monkeypatch.setattr(fc, '_start', lambda path: held.wait(20))
    began = time.monotonic()
    assert start_test.probe()[0] and time.monotonic() - began < 2          # nobody lets the copy go on before the picture
    cmd = g3(start_test.stock, **NO_COPY)
    assert cmd[0] == start_test.stock and fc.log_line(cmd, goggles3=True).endswith('is not used (it was not ready in 0.3 s)')
    held.set()
    for t in threading.enumerate():
        if t.name == 'ffmpeg-bt709':
            t.join(20)
    assert g3(start_test.stock, **NO_COPY)[0] == start_test.ours


def test_a_copy_that_a_scanner_removes_later_is_not_started(packaged):
    fc.prepare(str(packaged.stock))
    packaged.ours.unlink()
    cmd = g3(packaged.stock, **NO_COPY)
    assert cmd[0] == str(packaged.stock) and fc.log_line(cmd, goggles3=True).endswith('is not used (it is no longer there)')


def test_a_copy_that_cannot_be_started_keeps_the_chain_with_the_published_file(start_test):
    """A later start in the same run: a virus scanner or Windows refuses our copy now. The chain stays, not a slower one."""
    fc.prepare(start_test.stock)
    before = g3(start_test.stock, **NO_COPY)
    assert before[0] == start_test.ours
    start_test.copied = OSError(225, 'the file contains a virus')
    ok, why = start_test.probe()
    assert ok and why.startswith('no resize'), why
    assert start_test.programs() == [start_test.ours, start_test.stock]
    assert start_test.started[0][1:] == start_test.started[1][1:]        # the same test, only the program differs
    assert e._NATIVE_OK == {e._native_key('h264_nvenc', 0): True}         # so the session takes the no-copy chain
    cmd = g3(start_test.stock, **NO_COPY)
    assert cmd == [start_test.stock] + before[1:]
    line = fc.log_line(cmd, goggles3=True)
    assert 'BT.601' in line and 'our copy of FFmpeg with BT.709 is not used (' in line and 'virus' in line
    assert start_test.probe()[0] and start_test.programs()[2:] == [start_test.stock]      # not asked again


@pytest.mark.parametrize('published, kept', [(0, False), (1, True)])
def test_a_test_that_fails_only_with_our_copy_costs_the_copy_and_not_the_chain(start_test, published, kept):
    fc.prepare(start_test.stock)
    start_test.copied, start_test.published = 1, published
    assert start_test.probe()[0] is (not published)
    assert (g3(start_test.stock, **NO_COPY)[0] == start_test.ours) is kept      # a locked screen says nothing about our copy


def test_when_the_published_file_does_not_start_either_the_test_ends_with_its_reason(start_test):
    fc.prepare(start_test.stock)
    start_test.copied, start_test.published = OSError('our copy'), OSError('the published one too')
    ok, why = start_test.probe()
    assert not ok and 'the published one too' in why
    assert start_test.programs()[:2] == [start_test.ours, start_test.stock] and len(start_test.started) <= 3


def test_a_held_copy_costs_one_wait_and_not_the_chain(start_test):
    """A scanner lets our copy start and then holds it: the test's 25 s are over once, not at each further start."""
    fc.prepare(start_test.stock)
    start_test.copied = subprocess.TimeoutExpired('ffmpeg', 25)
    ok, why = start_test.probe()
    assert ok and why.startswith('no resize'), why
    assert start_test.probe()[0]
    assert start_test.programs() == [start_test.ours, start_test.stock, start_test.stock]
    line = fc.log_line(g3(start_test.stock, **NO_COPY), goggles3=True)
    assert 'BT.601' in line and line.endswith('is not used (no frames within 25 s)')


def test_no_reason_in_the_log_or_in_a_report_names_a_folder_of_the_person(monkeypatch, tmp_path):
    """An invented person. A short Windows name (ANNPYL~1) is a piece of the name that the report's own rules do not know."""
    for var in ('LOCALAPPDATA', 'APPDATA', 'USERPROFILE', 'HOME', 'TEMP', 'TMP'):
        monkeypatch.setenv(var, str(tmp_path))
    assert feedback.base_dir() == tmp_path / 'ShramkoGogglesLink'            # nothing here can reach this PC's own reports
    home, lines = 'C:\\Users\\Ann Pylvon', []
    monkeypatch.setattr(fc, 'kind', lambda path: fc.STOCK)
    for folder in (home, 'C:\\Users\\ANNPYL~1'):
        stock = folder + '\\AppData\\Local\\Temp\\_MEI198282\\ffmpeg.exe'
        ours = os.path.dirname(stock) + '\\bt709\\ffmpeg.exe'
        for error, said in ((PermissionError(13, 'Access is denied', ours), 'Access is denied'),
                            (subprocess.TimeoutExpired([ours, '-version'], 60), 'it did not answer in 60 s')):
            monkeypatch.setattr(fc, 'COPIES', {})
            monkeypatch.setattr(fc, '_make', _raise(error))
            fc.prepare(stock)                                                # it cannot be made or started
            lines.append(fc.log_line(g3(stock, **NO_COPY), goggles3=True))
            fc.COPIES[stock] = ours
            assert fc.refuse(ours, error) == stock                           # it is refused later
            lines.append(fc.log_line(g3(stock, **NO_COPY), goggles3=True))
            assert all(ln.endswith('is not used (%s)' % said) for ln in lines[-2:]), lines[-2:]
    log = tmp_path / 'run.log'
    log.write_text('\n'.join(lines), encoding='utf-8')
    ctx = feedback.make_ctx(env={'USERNAME': 'Ann Pylvon', 'USERPROFILE': home}, full_name='', hostname='SYNTH-PC01')
    report = feedback.collect(log, 'user', release='1.10.4', ctx=ctx).groups[1]['runLog']
    assert len(report) == 8 and all('our copy of FFmpeg with BT.709 is not used (' in ln for ln in report)
    for text in lines + report:
        assert not re.search(r'pylvon|annpyl|users|appdata', text, re.I), text


# ---- the copy passed its test and does not work in the session ------------------------------------------------------------

def test_a_copy_refused_at_the_sessions_start_gives_way_to_the_published_file(monkeypatch, tmp_path):
    monkeypatch.setattr(fc, 'COPIES', {'ffmpeg': str(tmp_path / 'taken.exe')})
    monkeypatch.setattr(fc, 'WHY', {})
    starts, lines, rx = [], [], sender.Receiver()

    def command(ffmpeg, *a, **k):
        starts.append(fc.COPIES[ffmpeg] or sys.executable)
        return [starts[-1], '-c', sender.FAKE, '60', '12']
    monkeypatch.setattr(e, 'encoder_command', command)
    args = types.SimpleNamespace(source='test', mbit=40, display=0, keyframe_seconds=1, frames=1, fps=60, encoder=None,
                                 capture=None, ffmpeg=None, framing='annexb', host='127.0.0.1', port=rx.port, headtrack=False,
                                 opentrack_port=0, blind_seconds=1e9, on_stats=lines.append, on_goggles_log=lambda s: None,
                                 on_picture=lambda *a: None, quiet=True, on_stop=lambda: None)
    r = e.session(args, 'ffmpeg', 'ddagrab', 'h264_nvenc', 60)
    rx.stop.set()
    assert starts == [str(tmp_path / 'taken.exe'), sys.executable] and r['sent'] >= 1, (starts, r)
    assert fc.COPIES == {'ffmpeg': ''} and fc.WHY['ffmpeg']


@pytest.mark.parametrize('ends, starts_with_the_copy', [
    ([dict(reason='ended', err='', sent=0)], 1),                             # a scanner ends it: it says nothing
    ([dict(reason='ended', err='some error', sent=0)] * 2, 2),               # said something: once more, then not
    ([dict(reason='restart', err='encoder stalled', sent=0)], 1),            # a scanner holds it
    ([dict(reason='ended', err='', sent=500)] * 2, 3),                       # it gave pictures: ours stays
], ids=['ended by a scanner', 'an error', 'held', 'worked'])
def test_a_copy_that_gives_no_picture_gives_way_to_the_published_file(packaged, monkeypatch, ends, starts_with_the_copy):
    fc.prepare(str(packaged.stock))
    monkeypatch.setattr(e, 'CAPTURE_RESTART_S', 0)
    used, left = [], [dict(x) for x in ends] + [dict(reason='probe done', err='', sent=1)]

    def session(args, ffmpeg, capture, encoder, fps):
        used.append(g3(ffmpeg, **NO_COPY)[0])
        return dict(dict(shown=0, seconds=1.0, goggles_log=[]), **left.pop(0))
    monkeypatch.setattr(e, 'session', session)
    args = types.SimpleNamespace(fps=60, gpu_paths={'h264_nvenc'}, frames=0)
    e._stream_one(args, str(packaged.stock), 'ddagrab', 'h264_nvenc', dict(sent=0, shown=0, sessions=0), [], lambda t: None)
    want = [str(packaged.ours)] * starts_with_the_copy
    assert used == (want + [str(packaged.stock)] * 3)[:len(ends) + 1]


# ---- two windows at once --------------------------------------------------------------------------------------------------

ONE_WINDOW = """
import os, sys, time
sys.path.insert(0, sys.argv[1])
import ffmpeg_copy as fc
sys.frozen, sys._MEIPASS = True, sys.argv[2]
fc.STOCK_SHA256, fc.OURS_SHA256, fc._start, fc.WAIT_S = sys.argv[3], sys.argv[4], lambda p: None, 60
while time.time() < float(sys.argv[5]):
    pass
stock = os.path.join(sys._MEIPASS, 'ffmpeg.exe')
fc.prepare(stock)
print(fc._sha256(open(fc.with_bt709(stock), 'rb')), fc.COPIES[stock], fc.WHY[stock], sep='|')
"""


def test_two_windows_at_once_share_one_copy_and_nobody_replaces_it(packaged):
    at = time.time() + 2
    windows = [subprocess.Popen([sys.executable, '-X', 'utf8', '-c', ONE_WINDOW, str(ROOT / 'orchestrator'), str(packaged.bundle),
                                 packaged.stock_sha, packaged.right_sha, str(at)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                encoding='utf-8') for _ in range(3)]
    said = [w.communicate(timeout=120)[0].strip().split('|') for w in windows]
    assert [s[:2] for s in said] == [[packaged.right_sha, str(packaged.ours)]] * 3, said
    assert os.listdir(packaged.ours.parent) == ['ffmpeg.exe']


def test_a_copy_that_is_there_already_is_used_and_not_touched(packaged):
    packaged.ours.parent.mkdir()
    shutil.copy(packaged.right, packaged.ours)
    os.utime(packaged.ours, ns=(1, 10 ** 18))
    with open(packaged.ours, 'rb'):                        # another window runs it
        fc.prepare(str(packaged.stock))
    assert g3(packaged.stock, **NO_COPY)[0] == str(packaged.ours) and os.stat(packaged.ours).st_mtime_ns == 10 ** 18


def test_a_test_result_kept_for_the_copy_is_found_by_the_name_the_program_uses(packaged, monkeypatch):
    """Issue #300's answer is kept per ffmpeg; the no-copy chain runs another file than encoder_command is asked with."""
    monkeypatch.setattr(e, 'NVENC_REFS0', {})
    monkeypatch.setattr(e, '_NVENC_REFS_SAID', [])
    fc.prepare(str(packaged.stock))
    monkeypatch.setattr(e.subprocess, 'run', _raise(OSError('no')))
    cmd = g3(packaged.stock, **NO_COPY)
    assert cmd[0] == str(packaged.ours) and cmd[cmd.index('-refs') + 1] == '1'
    e.nvenc_refs_retry(cmd, types.SimpleNamespace(returncode=1, stderr=e.NVENC_REFS_ERROR.encode()))
    assert e.NVENC_REFS0 == {str(packaged.stock): ''}


# ---- Goggles 2 and Integra: as before ---------------------------------------------------------------------------------

@pytest.mark.parametrize('chain', ['no copy (the flag)', 'gfxcapture'])
def test_goggles_2_and_integra_stay_with_the_published_ffmpeg_and_its_matrix(packaged, monkeypatch, chain):
    ff = bridge.find_ffmpeg()
    assert Path(ff) == packaged.stock
    fc.prepare(ff)                               # a Goggles 3 session made the copy before: still not theirs
    raw = integra.CMDS[0] if chain.startswith('no') else integra.CMDS[3]
    raw = [ff] + [c.replace('hwdownload,format=bgra,', '') if chain == 'gfxcapture' else c for c in raw[1:]]
    if chain == 'gfxcapture':                    # goggles-bridge hands gfxcapture's RGB to NVENC as it is
        raw[raw.index('-vf') + 1] = 'fps=100'
    cmd = bridge.bridge_command(raw, f1c.fake_settings('d', ff), 'new', chain.startswith('no'))
    assert cmd[0] == ff and fc.rgb_to_nvenc(cmd)
    assert fc.log_line(cmd) == ('colours: BT.601 (the graphics card converts); FFmpeg: 9.1 as published (gyan.dev essentials)')


# ---- from source ------------------------------------------------------------------------------------------------------

def test_from_source_the_copy_lies_in_the_programs_work_folder_and_stays(source_run):
    stock = str(source_run.stock)
    fc.prepare(stock)
    assert g3(stock, **NO_COPY)[0] == str(source_run.made) and _sha(source_run.made) == source_run.right_sha
    assert not source_run.ours.parent.exists()             # nothing beside the person's own ffmpeg.exe


# ---- the build --------------------------------------------------------------------------------------------------------

def test_the_installer_carries_one_ffmpeg_the_published_one():
    spec = SPEC.read_text(encoding='utf-8')
    call = next(n for n in ast.walk(ast.parse(spec)) if isinstance(n, ast.Call) and getattr(n.func, 'id', '') == 'Analysis')
    binaries = ast.unparse(next(k.value for k in call.keywords if k.arg == 'binaries'))
    assert "(FFMPEG, '.')" in binaries and 'bt709' not in spec and "'ffmpeg_copy'" in spec


# ---- the pins and the licence notice ------------------------------------------------------------------------------------

def test_both_hashes_and_the_notice_of_the_change_are_in_the_package():
    text = (ROOT / 'packaging' / 'licenses' / 'ffmpeg-SOURCE.txt').read_text(encoding='utf-8')
    assert (fc.STOCK_SHA256, fc.OURS_SHA256) == (STOCK_SHA, OURS_SHA)
    assert re.findall(r'^SHA-256 of ffmpeg\.exe: (\w+)$', text, re.M) == [STOCK_SHA]
    assert re.findall(r'^SHA-256 of the changed copy: (\w+)$', text, re.M) == [OURS_SHA]
    for need in ('not changed by us', 'libavcodec/nvenc.c,\nline 1170', 'https://ffmpeg.org/releases/ffmpeg-9.1.tar.xz',
                 'packaging/ffmpeg_bt709.patch', 'orchestrator/ffmpeg_copy.py', 'section 5(a)', '2026-12-31',
                 'to_nv_color_matrix(AVCOL_SPC_BT470BG)', 'to_nv_color_matrix(AVCOL_SPC_BT709)'):
        assert need in text, need
    assert 'offset 0x%x of the copy is 1 instead of 5' % (fc.OFFSET + 6) in text and 'Size: %d bytes' % fc.SIZE in text
    for name in ('THIRD_PARTY.md', 'NOTICE', 'packaging/licenses/THIRD_PARTY.md', 'packaging/licenses/NOTICE.txt'):
        body = (ROOT / name).read_text(encoding='utf-8')
        assert '2026-12-31' in body and 'line 1170' in body and 'ffmpeg_bt709.patch' in body, name
        assert 'on your PC' in body and 'twice' not in body and 'second copy' not in body, name


def test_the_source_patch_is_the_same_change_and_lies_in_the_package_too():
    patch = (ROOT / 'packaging' / 'ffmpeg_bt709.patch').read_text(encoding='utf-8')
    assert patch == (ROOT / 'packaging' / 'licenses' / 'ffmpeg_bt709.patch').read_text(encoding='utf-8')
    changed = [ln for ln in patch.splitlines() if re.match(r'[-+](?![-+])', ln)]
    assert changed == ['-        vui->colourMatrix = to_nv_color_matrix(AVCOL_SPC_BT470BG);',
                       '+        vui->colourMatrix = to_nv_color_matrix(AVCOL_SPC_BT709);']


# ---- the log line of each start -----------------------------------------------------------------------------------------

def test_the_matrix_of_each_chain(packaged):
    stock = str(packaged.stock)
    fc.prepare(stock)
    assert fc.log_line(g3(stock, **NO_COPY), goggles3=True) == (
        'colours: BT.709 (the graphics card converts); FFmpeg: 9.1, our copy that converts RGB with BT.709')
    assert fc.matrix(g3(stock)) == fc.matrix(g3(stock, capture='gdigrab')) == 'BT.709'
    assert fc.matrix(['ff', '-vf', 'scale=1920:1080,format=nv12', '-c:v', 'h264_nvenc']).startswith('BT.601')
    assert fc.matrix(g3('unknown-build', **NO_COPY)).endswith('not checked with this FFmpeg)')
    assert fc.check_line(stock).endswith('BT.709, with our copy that is made at the start') and fc.check_line('ff.exe') == ''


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
