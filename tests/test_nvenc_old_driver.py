"""1.6.7 (lane fix-a F2): an NVIDIA driver too old for our ffmpeg is said in words: which driver, and what helps.

The shipped ffmpeg needs driver 610; a GTX 1060 gets 582 at most (reports A-20261207-0009, A-20261210-0001). Until
1.6.6 the probe kept only "Error while opening encoder - maybe incorrect parameters" and nobody learned the reason."""
import re
import sys
from pathlib import Path

import autotune
import eyepiece_pc as ep
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# ffmpeg's lines for it (nvenc.c; the numbers of A-20261207-0009)
OLD_DRIVER = ('[h264_nvenc @ 000001] Driver does not support the required nvenc API version. Required: 13.1 Found: 13.0\n'
              '[h264_nvenc @ 000001] The minimum required Nvidia driver for nvenc is 610.00 or newer\n'
              '[vost#0:0/h264_nvenc @ 000002] [enc:h264_nvenc @ 000003] Error while opening encoder - maybe incorrect '
              'parameters such as bit_rate, rate, width or height.\n'
              '[fc#0 @ 000004] Task finished with error: Function not implemented\n'
              '[out#0/null @ 000005] Nothing was written into output file\n')
CUDA = '[h264_nvenc @ 000001] Cannot load cuMemAllocAsync\n[vost#0:0/h264_nvenc @ 02] Error while opening encoder\n'
OTHER = '[h264_nvenc @ 000001] OpenEncodeSessionEx failed: unsupported device (2)\nError while opening encoder\n'


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    getattr(ep, 'NVENC_DRIVER', {}).clear()     # getattr: the negative control runs on the old code
    import gpu_probe                            # 1.7.0 I3: the cards of the PC that runs the tests never decide one
    monkeypatch.setattr(gpu_probe, 'analyze', lambda *a, **k: {'adapters': []})
    yield
    getattr(ep, 'NVENC_DRIVER', {}).clear()     # getattr: the negative control runs on the old code


@pytest.mark.parametrize('text, want', [(OLD_DRIVER, '610'), (CUDA, '610'), (OTHER, None), ('', None), (None, None),
                                        ('The minimum required Nvidia driver for nvenc is 570.0 or newer', '570')])
def test_the_driver_number_comes_from_ffmpegs_own_words(text, want):
    assert autotune.nvenc_old_driver(text) == want


def test_the_probe_keeps_the_reason():
    out = ' | '.join(ep.error_lines(OLD_DRIVER))
    assert 'nvenc API version. Required: 13.1 Found: 13.0' in out[:160]      # what the run log shows of it
    assert any(ep._is_error_line(ln) for ln in OLD_DRIVER.splitlines()[:1])  # the GPU path's filter keeps it too
    assert 'Error while opening encoder' in ep.error_lines(OTHER)[-1]        # other failures: as before


def test_explain_says_the_driver():
    # 1.7.0 I3: an RTX card (a GTX 1060 never gets 610: test_explain_names_the_old_card_and_says_no_update)
    msgs = autotune.explain({'adapters': [{'index': 0, 'vendor': 'nvidia', 'name': 'NVIDIA GeForce RTX 2060'}]},
                            {'h264_nvenc': (False, ' | '.join(ep.error_lines(OLD_DRIVER)))})
    assert any('Update it to 610 or newer' in m for m in msgs), msgs


class _R:
    def __init__(self, code, err):
        self.returncode, self.stderr = code, err.encode()


def _stream(monkeypatch, encoder, err, code=1):
    """The ladder's NVENC probe ends with `err`, then one session runs on `encoder`; the run-log lines."""
    monkeypatch.setattr(ep.subprocess, 'run', lambda *a, **k: _R(code, err))
    ep._probe_run(['ffmpeg', '-c:v', 'h264_nvenc'])
    lines = []
    args = type('A', (), dict(fps=0, gpu_paths=None, recorder=None))()

    def session(*a):
        raise ep.GogglesLost('end of the test')
    monkeypatch.setattr(ep, 'session', session)
    monkeypatch.setattr(ep, 'park_if_stopping', lambda: None)
    with pytest.raises(Exception):                                          # noqa: B017 - the loop's only way out
        ep._stream_one(args, 'ffmpeg', 'ddagrab', encoder, dict(sent=0, shown=0, sessions=0), [], lines.append)
    return lines


def test_the_processor_run_says_why_and_what_helps(monkeypatch):
    lines = _stream(monkeypatch, 'libx264', OLD_DRIVER)
    said = [ln for ln in lines if ln.startswith('The NVIDIA driver on this PC is older')]
    assert len(said) == 1 and '610 or newer' in said[0] and '50 frames per second' in said[0]
    assert not re.search(r'upgrade|new card|ms\b', said[0])


@pytest.mark.parametrize('encoder, err, code', [('h264_qsv', OLD_DRIVER, 1), ('libx264', OTHER, 1), ('libx264', '', 0)])
def test_no_word_about_the_driver_otherwise(monkeypatch, encoder, err, code):
    assert not any('NVIDIA driver' in ln for ln in _stream(monkeypatch, encoder, err, code))


def test_an_nvenc_that_opens_again_forgets_the_driver(monkeypatch):
    ep.note_nvenc_driver(['-c:v', 'h264_nvenc'], False, OLD_DRIVER)
    ep.note_nvenc_driver(['-c:v', 'libx264'], True, '')
    assert ep.NVENC_DRIVER == {'needs': '610'}
    ep.note_nvenc_driver(['-c:v', 'h264_nvenc'], True, '')
    assert ep.NVENC_DRIVER == {}


def test_the_window_gets_one_notice_and_has_the_words():
    import json

    from gui import stream

    class S:
        got = []

        def _emit(self, name, payload):
            self.got.append((name, payload))
    ev = stream.Events(S(), 'receiver')
    line = ep.NVENC_DRIVER_LINE % '610'
    ev.line('  ' + line)
    ev.line(line)
    notes = [p for n, p in S.got if n == 'notice']
    assert notes == [{'kind': 'receiver', 'id': 'nvenc_driver', 'n': 610, 'gpu': None, 'text': line}]
    home = (ROOT / 'gui' / 'ui' / 'screens' / 'home.html').read_text(encoding='utf-8')
    assert "p.id === 'nvenc_driver'" in home and "ggl.t('home.nvenc_driver'" in home
    for p in (ROOT / 'gui' / 'ui' / 'i18n').glob('*.json'):
        assert '{n}' in json.loads(p.read_text(encoding='utf-8'))['home.nvenc_driver'], p.name


# ---- the Goggles 2 / Integra path (orchestrator/bridge_goggles2.py): the processor is its last step (lane 186,
# ---- tests/test_bridge_186_x264.py); here that fails too, so the run ends with the card's reason

def _choose(tmp_path, stderr, problem=None):
    import types

    import test_bridge_161_f1c as f1c
    runs = []

    def run(cmd, **kw):
        if 'libx264' in cmd:
            return f1c.subprocess.CompletedProcess(cmd, 1, '', '[libx264 @ 000006] malloc of size 1 failed\n')
        runs.append(cmd)
        return f1c.subprocess.CompletedProcess(cmd, 1, '', stderr)

    def check(s, run):
        own = f1c.fake_check_encoder(s, run=run)
        return problem if problem and s.encoder == 'nvenc' else own      # goggles-bridge says it for NVENC only
    up = types.SimpleNamespace(engine=types.SimpleNamespace(check_encoder=check, BridgeSettings=f1c.fake_settings,
                                                            encoder_command=f1c.cmd_of))
    logged = []
    with pytest.raises(f1c.bridge.BridgeError) as e:
        f1c.bridge.choose_settings(up, {}, 'x.dll', 'ffmpeg.exe', 'new', lambda t: None, logged.append,
                                   tmp_path / 'run.jsonl', run=run)
    return str(e.value), runs, logged


UPSTREAM_PROBLEM = ('Update your NVIDIA driver. For GTX 10-series cards, try FFmpeg 8.1 if the latest driver still fails.')


@pytest.mark.parametrize('stderr, problem', [(OLD_DRIVER, None), (OLD_DRIVER, UPSTREAM_PROBLEM),
                                             ('Task finished with error: Function not implemented', UPSTREAM_PROBLEM)])
def test_integra_says_the_driver_once_and_never_another_ffmpeg(tmp_path, stderr, problem):
    text, runs, _ = _choose(tmp_path, stderr, problem)
    assert 'Update the NVIDIA driver to 610 or newer' in text and 'Nothing but the identity request was sent to the goggles' in text
    assert 'FFmpeg 8.1' not in text and 'GTX 900 or 10 series' in text
    assert len(runs) == 1                        # fps and bitrate cannot change it: no four failing tries


def test_integra_other_nvenc_failures_keep_their_text(tmp_path):
    text, runs, _ = _choose(tmp_path, OTHER)
    assert 'driver is older' not in text and len(runs) == 4


# ---- train 1.7.0 I3 (A-20261205-0009): a card whose NVIDIA drivers end before 610 never hears "update to 610"

def _card(name, driver, vendor='nvidia', vendor_id=0x10DE, index=0):
    return {'index': index, 'vendor': vendor, 'vendor_id': vendor_id, 'name': name, 'driver': driver, 'software': False}


GTX1070 = {'adapters': [_card('NVIDIA GeForce GTX 1070', '32.0.15.8157')]}
RTX3060 = {'adapters': [_card('NVIDIA GeForce RTX 3060', '32.0.15.6094')]}
INTEL_UHD = _card('Intel(R) UHD Graphics 630', '31.0.101.2111', 'intel', 0x8086, 1)
BASIC = dict(_card('Microsoft Basic Render Driver', '10.0.19041.5794', 'microsoft', 0x1414, 2), software=True)


@pytest.mark.parametrize('windows, nvidia', [('32.0.15.8157', '581.57'), ('31.0.15.3699', '536.99'),
                                             ('27.21.14.5671', '456.71'), ('', ''), ('31.0.15', '')])
def test_the_windows_driver_version_reads_as_nvidias_number(windows, nvidia):
    import gpu_probe
    assert gpu_probe.nvidia_driver(windows) == nvidia


@pytest.mark.parametrize('name, old', [
    ('NVIDIA GeForce GTX 1070', True), ('NVIDIA GeForce GTX 970', True), ('NVIDIA GeForce GTX 750 Ti', True),
    ('NVIDIA GeForce GTX 960M', True), ('NVIDIA GeForce GTX 1080 Ti', True), ('NVIDIA TITAN Xp', True),
    ('NVIDIA TITAN X (Pascal)', True), ('NVIDIA TITAN V', True), ('Quadro P2000', True), ('Quadro M1200', True),
    ('NVIDIA Quadro GV100', True), ('NVIDIA GeForce GT 1030', True), ('NVIDIA GeForce MX150', True),
    ('NVIDIA GeForce 940MX', True),
    ('NVIDIA GeForce RTX 3060', False), ('NVIDIA GeForce GTX 1650', False), ('NVIDIA GeForce GTX 1660 SUPER', False),
    ('NVIDIA GeForce GTX 1630', False), ('NVIDIA TITAN RTX', False), ('Quadro RTX 4000', False),
    ('NVIDIA RTX A2000', False), ('NVIDIA GeForce MX450', False), ('NVIDIA T1000', False)])
def test_which_cards_never_get_the_610_driver(name, old):
    import gpu_probe
    assert gpu_probe.old_nvidia_generation(name) is old


def test_a_pc_that_also_has_a_newer_nvidia_card_keeps_the_update_advice():
    import gpu_probe
    both = {'adapters': GTX1070['adapters'] + [_card('NVIDIA GeForce RTX 3060', '32.0.15.8157', index=1)]}
    assert gpu_probe.old_nvidia_card(both) is None
    assert gpu_probe.old_nvidia_card(GTX1070) == ('NVIDIA GeForce GTX 1070', '581.57')
    assert gpu_probe.old_nvidia_card({'adapters': [INTEL_UHD]}) is None


def test_explain_names_the_old_card_and_says_no_update():
    nvenc = {'h264_nvenc': (False, ' | '.join(ep.error_lines(OLD_DRIVER)))}
    msgs = [m for m in autotune.explain(GTX1070, nvenc) if m.startswith('NVENC did not open')]
    assert len(msgs) == 1 and 'NVIDIA GeForce GTX 1070' in msgs[0] and 'does not help' in msgs[0], msgs
    assert 'Update it to' not in msgs[0]
    assert any('Update it to 610 or newer' in m for m in autotune.explain(RTX3060, nvenc))   # RTX keeps it


def test_the_processor_run_on_a_gtx_1070_says_what_is_true(monkeypatch):
    from gui import stream
    lines = _stream_with(monkeypatch, GTX1070)
    said = [ln for ln in lines if 'NVIDIA GeForce GTX 1070' in ln]
    assert len(said) == 1 and '(installed: 581.57)' in said[0] and 'does not help' in said[0], lines
    assert '50 frames per second' in said[0] and not any('Update the NVIDIA driver' in ln for ln in lines)
    assert not stream.NVENC_DRIVER_LINE.search(said[0])       # the window's "update to 610" notice is not raised
    rtx = _stream_with(monkeypatch, RTX3060)
    assert any(ln.startswith('The NVIDIA driver on this PC is older') and '610 or newer' in ln for ln in rtx), rtx


def _stream_with(monkeypatch, analysis):
    getattr(ep, 'NVENC_DRIVER', {}).clear()
    monkeypatch.setattr(ep.subprocess, 'run', lambda *a, **k: _R(1, OLD_DRIVER))
    ep._probe_run(['ffmpeg', '-c:v', 'h264_nvenc'])
    lines = []
    args = type('A', (), dict(fps=0, gpu_paths=None, recorder=None, analysis=analysis))()

    def session(*a):
        raise ep.GogglesLost('end of the test')
    monkeypatch.setattr(ep, 'session', session)
    monkeypatch.setattr(ep, 'park_if_stopping', lambda: None)
    with pytest.raises(Exception):                                          # noqa: B017 - the loop's only way out
        ep._stream_one(args, 'ffmpeg', 'ddagrab', 'libx264', dict(sent=0, shown=0, sessions=0), [], lines.append)
    return lines


@pytest.mark.parametrize('stderr, problem', [(OLD_DRIVER, None), ('Task finished with error', UPSTREAM_PROBLEM)])
def test_integra_on_a_gtx_1070_is_not_told_to_update(tmp_path, monkeypatch, stderr, problem):
    import gpu_probe
    monkeypatch.setattr(gpu_probe, 'analyze', lambda *a, **k: GTX1070)
    text, runs, _ = _choose(tmp_path, stderr, problem)
    assert 'NVIDIA GeForce GTX 1070' in text and '(installed: 581.57)' in text and 'does not help' in text, text
    assert 'Update the NVIDIA driver' not in text and 'FFmpeg 8.1' not in text and len(runs) == 1
    assert 'Nothing but the identity request was sent to the goggles' in text


def test_the_run_log_carries_the_driver_versions(monkeypatch):
    import gpu_probe
    pc = {'adapters': GTX1070['adapters'] + [INTEL_UHD, BASIC]}
    want = 'NVIDIA GeForce GTX 1070 (NVIDIA driver 581.57); Intel(R) UHD Graphics 630 (driver 31.0.101.2111)'
    assert gpu_probe.graphics_line(pc) == want
    lines = []
    assert ep.log_video_cards(pc, lines.append) is pc and lines == ['Video cards: ' + want]
    import test_bridge_161_f1c as f1c
    assert f1c.bridge.video_cards_line(lambda: pc) == want
    assert ep.log_video_cards(None, lines.append) is None and len(lines) == 1          # nothing read: no line
