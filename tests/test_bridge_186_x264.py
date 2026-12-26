"""Lane 186-bridge-x264 (B-003, B-008): the Goggles 2 / Integra path encodes with the processor (libx264) when no graphics
card encoder of this PC works, tries ddagrab when NVENC refuses the frames of gfxcapture, and the run log keeps the
first and the last lines of FFmpeg's output.

Fakes only (tests/test_bridge_161_f1c.py: fake goggles-bridge, fake encoder tests), plus the command of goggles-bridge
itself where it is fetched. No goggles, no USB, no launcher, no ffmpeg run.
"""
import json
import re
import subprocess
import sys
import types
from pathlib import Path

import pytest
import test_b006_low_fps_182 as b006
import test_bridge_161_f1c as f1c

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'orchestrator'))
sys.path.insert(0, str(ROOT))

import feedback  # noqa: E402

from gui import stream  # noqa: E402

bridge = f1c.bridge
try:
    UP = bridge.load_upstream()
except bridge.BridgeError:
    UP = None
needs_upstream = pytest.mark.skipif(UP is None, reason='goggles-bridge not fetched (scripts/fetch_upstreams.ps1)')

# What the shipped FFmpeg 9.1 says with an NVIDIA driver under 610 (measured with a stand-in nvEncodeAPI64.dll that
# answers NVENC 13.0: the analysis of B-003, section 5); the cause is in the first two lines
OLD_DRIVER = """[h264_nvenc @ 000001f0a1b2c3d4] Driver does not support the required nvenc API version. Required: 13.1 Found: 13.0
[h264_nvenc @ 000001f0a1b2c3d4] The minimum required Nvidia driver for nvenc is 610.00 or newer
[vost#0:0/h264_nvenc @ 000001f0a1b2c3d5] [enc:h264_nvenc @ 000001f0a1b2c3d6] Error while opening encoder
[vf#0:0 @ 000001f0a1b2c3d7] Error sending frames to consumers: Function not implemented
[vf#0:0 @ 000001f0a1b2c3d7] Task finished with error code: -40 (Function not implemented)
[vf#0:0 @ 000001f0a1b2c3d7] Terminating thread with return code -40 (Function not implemented)
[vost#0:0/h264_nvenc @ 000001f0a1b2c3d5] Task finished with error code: -40 (Function not implemented)
[vost#0:0/h264_nvenc @ 000001f0a1b2c3d5] Terminating thread with return code -40 (Function not implemented)
[out#0/null @ 000001f0a1b2c3d8] Nothing was written into output file, because at least one of its streams received no packets.
"""
NO_DEVICE = '[h264_nvenc @ 000001f0a1b2c3d4] OpenEncodeSessionEx failed: no encode device (1): (no details)\n'
# the session limit, real on an RTX 4090 (driver 616.92) with all 12 sessions in use (delta review of lane 186)
NVENC_BUSY = ('[h264_nvenc @ 000001f0a1b2c3d4] OpenEncodeSessionEx failed: incompatible client key (21): (no details)\n'
              '[h264_nvenc @ 000001f0a1b2c3d4] No capable devices found\n')
NO_GRAB = '[Parsed_ddagrab_0 @ 000001f0a1b2c3d9] Selected output not supported\n'
CANNOT = ('[h264_nvenc @ 000001f0a1b2c3d4] cuInit(0) failed -> CUDA_ERROR_NO_DEVICE: no CUDA-capable device is detected\n'
          '[h264_nvenc @ 000001f0a1b2c3d4] No capable devices found\n')
# texts that prove nothing (the reviewer's; 13, 18, 20 and the CUDA memory one built from the strings in ffmpeg.exe)
NOT_PROOF = {
    'session limit (21)': (NVENC_BUSY, 'busy'),
    'out of memory (10)': ('[h264_nvenc @ 01] OpenEncodeSessionEx failed: out of memory (10): (no details)\n', 'busy'),
    'encoder busy (18)': ('[h264_nvenc @ 01] Failed locking bitstream buffer: encoder busy (18): x\n', 'busy'),
    'lock busy (13)': ('[h264_nvenc @ 01] Failed locking bitstream buffer: lock busy (13): x\n', 'busy'),
    'video memory full': ('[h264_nvenc @ 01] dl_fn->cuda_dl->cuCtxCreate(&ctx->cu_context_internal, 0, cu_device) failed '
                          '-> CUDA_ERROR_OUT_OF_MEMORY: out of memory\n[h264_nvenc @ 01] No capable devices found\n', 'busy'),
    'generic error (20)': ('[h264_nvenc @ 01] OpenEncodeSessionEx failed: generic error (20): x\n', 'again'),
    'invalid param (8)': ('[h264_nvenc @ 01] InitializeEncoder failed: invalid param (8): (no details)\n', 'again'),
    'unknown text': ('[h264_nvenc @ 01] something new\n', 'again'),
    'a crash without text': ('', 'again'),
}
PROOF = {
    'no CUDA device': CANNOT,
    'codec not supported': '[h264_nvenc @ 01] Codec not supported\n[h264_nvenc @ 01] No capable devices found\n',
    'card too old': '[h264_nvenc @ 01] [ GPU #0 - < NVIDIA GeForce GT 710 > has Compute SM 3.5 ]\n'
                    '[h264_nvenc @ 01] does not support NVENC\n',
    'no NVIDIA library': '[h264_nvenc @ 01] Cannot load nvcuda.dll\n',
}
NO_DDAGRAB = "[AVFilterGraph @ 000001c2696f7700] No such filter: 'ddagrab'\nError parsing global options: Filter not found\n"
NO_NVENC = "[vost#0:0 @ 000001c2696f7700] Unknown encoder 'h264_nvenc'\n"
TIMEOUT = 'no frame in time'

GTX1060, RTX3060 = [('NVIDIA GeForce GTX 1060', 'nvidia')], [('NVIDIA GeForce RTX 3060', 'nvidia')]
INTEL, RADEON = [('Intel(R) UHD Graphics 630', 'intel')], [('AMD Radeon RX 7600', 'amd')]
NO_DLL = {'nvenc': False, 'amf': False}
NVENC_DLL, AMF_DLL = {'nvenc': True, 'amf': False}, {'nvenc': False, 'amf': True}


def settings(dll, ffmpeg, **kw):
    s = f1c.fake_settings(dll, ffmpeg, **kw)
    s.capture = kw.get('capture') or 'ddagrab'
    return s


REAL_CMD_OF = f1c.cmd_of


def cmd_of(s, frames=0):
    """f1c.cmd_of with the capture and the encoder of the settings, as goggles-bridge builds it."""
    cmd = REAL_CMD_OF(s, frames)
    if s.capture == 'gfxcapture':
        cmd[cmd.index('-i') + 1] = cmd[cmd.index('-i') + 1].replace('ddagrab=', 'gfxcapture=')
    return [c.replace('h264_nvenc', 'h264_amf') if s.encoder == 'amf' else c for c in cmd]


def what(cmd):
    """(capture, encoder, fps, Mbps) of one ffmpeg command."""
    text = ' '.join(cmd)
    return ('gfxcapture' if 'gfxcapture=' in text else 'ddagrab',
            next(e for e in ('libx264', 'h264_amf', 'h264_nvenc', 'h264_qsv') if e in cmd),
            int(cmd[cmd.index('-r') + 1]) if '-r' in cmd else f1c.fps_of(cmd), f1c.mbps_of(cmd))


class Pc:
    """run_bridge on a PC made of `cards`, `dlls` and `says(capture, encoder, fps, mbps)`: None = the test encode passes,
    a text = it fails with that stderr. The engine is a fake one that starts the encoder once."""

    def __init__(self, monkeypatch, tmp_path, cards, dlls, says, up=None):
        self.mp, self.dir, self.says = monkeypatch, tmp_path, says
        self.tests, self.cmds, self.started, self.said, self.logged, self.rows = [], [], [], [], [], []
        self.order, self.script, self.intel, self.argv = [], None, [], ()
        for name, value in (('video_cards', lambda *a, **k: list(cards)), ('encoder_dlls', lambda *a, **k: dict(dlls)),
                            ('video_cards_line', lambda *a, **k: 'cards'),
                            ('old_nvidia_card', lambda *a, **k: ('GTX 1060', '582.28') if cards == GTX1060 else None)):
            monkeypatch.setattr(bridge, name, value)
        for k in ('SHRAMKO_BRIDGE_ENC', 'SHRAMKO_BRIDGE_F1', 'SHRAMKO_BRIDGE_PREWARM', 'SHRAMKO_BRIDGE_X264'):
            monkeypatch.delenv(k, raising=False)
        pc = self
        self.speed, self.timed = 8.0, []                  # ms a picture of the processor's timing test: 60 fps
        monkeypatch.setattr(bridge, 'x264_speed', lambda ffmpeg, mbps=16, **k: (pc.timed.append(mbps), pc.speed)[1],
                            raising=False)

        class Engine:
            def __init__(self, s, log_path, **kw):
                pc.order.append('engine')
                self.settings, self.kw, pc.engine = s, kw, self

            def run(self):
                on = self.kw['on_event']
                on(dict(event='starting', encoder=self.settings.encoder))
                self.kw['process_factory'](pc.up.engine.encoder_command(self.settings), stdout=subprocess.PIPE)
                on(dict(event='streaming'))
                if pc.script:
                    pc.script(self)

        def check(s, run):
            monkeypatch.setattr(f1c, 'cmd_of', cmd_of)
            try:
                return f1c.fake_check_encoder(s, run=run)
            finally:
                monkeypatch.setattr(f1c, 'cmd_of', REAL_CMD_OF)
        engine = types.SimpleNamespace(BridgeEngine=Engine, BridgeSettings=settings, check_encoder=check,
                                       encoder_command=cmd_of)
        if up is not None:                # goggles-bridge's own settings, command and test
            engine = types.SimpleNamespace(BridgeEngine=Engine, BridgeSettings=up.engine.BridgeSettings,
                                           check_encoder=up.engine.check_encoder,
                                           encoder_command=up.engine.encoder_command)
        self.up = types.SimpleNamespace(root=Path('.'), engine=engine,
                                        usb=types.SimpleNamespace(UsbTransportError=type('UE', (Exception,), {})),
                                        session=types.SimpleNamespace(SessionError=type('SE', (Exception,), {})))

    def prewarm(self, cmd, **kw):
        if 'h264_qsv' in cmd and '--encoder=qsv' not in self.argv:    # lane 187-small: the Intel test after the processor's
            self.intel.append(list(cmd))                              # (tests/test_187_bridge_intel.py)
            out = self.says(*what(cmd))
            return subprocess.CompletedProcess(cmd, 0 if out is None else 1, '', out or '')
        self.cmds.append(list(cmd))
        self.tests.append(what(cmd))
        self.order.append('test')
        out = self.says(*self.tests[-1])
        if out == TIMEOUT:
            raise subprocess.TimeoutExpired(cmd, kw.get('timeout', 20), stderr='')
        return subprocess.CompletedProcess(cmd, 0 if out is None else 1, '', out or '')

    def run(self, *argv, model=None):
        identity = types.SimpleNamespace(code=model) if model else None
        self.argv = argv
        self.mp.setattr(bridge, 'ask_model_first', lambda *a, **k: identity)
        self.waited = []
        self.mp.setattr(bridge, 'pause', lambda seconds: self.waited.append(seconds))

        def popen(cmd, **kw):
            self.started.append(list(cmd))
            return types.SimpleNamespace(pid=1)
        self.result = bridge.run_bridge(f1c.dev(), [f1c.FLAG] + list(argv), self.said.append, self.logged.append,
                                        log_dir=self.dir, up=self.up, transport=lambda dll: None,
                                        process_factory=popen, console_close=lambda on_close: (lambda: None),
                                        prewarm_run=self.prewarm, hardware_check=True, identity_first=True)
        return self

    def fails(self, *argv, **kw):
        with pytest.raises(bridge.BridgeError) as e:
            self.run(*argv, **kw)
        return str(e.value)

    def processor_lines(self):
        return [t for t in self.said if 'processor' in t and not t.startswith('Goggles 2')]


KIND = [None] + ([UP] if UP else [])
kinds = pytest.mark.parametrize('up', KIND, ids=['fake', 'goggles-bridge'][:len(KIND)])


def only(*encoders, stderr=CANNOT):
    return lambda capture, encoder, fps, mbps: None if encoder in encoders else stderr


# ---- a PC that works today is not changed ----------------------------------------------------------------------

@kinds
@pytest.mark.parametrize('cards, dlls, encoder', [(RTX3060, NVENC_DLL, 'h264_nvenc'), (RADEON, AMF_DLL, 'h264_amf')])
def test_a_card_that_encodes_gets_one_test_and_its_own_command(monkeypatch, tmp_path, up, cards, dlls, encoder):
    monkeypatch.setattr(bridge, 'make_settings', _for_dll(dlls))
    pc = Pc(monkeypatch, tmp_path, cards, dlls, lambda *a: None, up).run()
    assert len(pc.tests) == 1 and pc.tests[0][:3] == ('ddagrab', encoder, 100)     # no extra test, the same first one
    assert pc.order == ['test', 'engine']
    s = pc.engine.settings
    want = bridge.bridge_command([str(c) for c in pc.up.engine.encoder_command(s)], s, 'new')
    assert pc.started == [want] and 'libx264' not in ' '.join(want) and not hasattr(s, 'x264')
    assert pc.processor_lines() == [] and not [t for t in pc.logged if 'libx264' in t]


REAL_MAKE = bridge.make_settings


def _for_dll(dlls):
    """goggles-bridge picks AMF by the installed DLL; the PC that runs the tests has its own ones."""
    def make(up, opts, dll, ffmpeg):
        if not opts.get('encoder') and dlls['amf'] and not dlls['nvenc']:
            opts = dict(opts, encoder='amf')
        return REAL_MAKE(up, opts, dll, ffmpeg)
    return make


def test_the_other_cards_encoder_comes_before_the_processor(monkeypatch, tmp_path):
    both, dlls = RTX3060 + RADEON, {'nvenc': True, 'amf': True}
    pc = Pc(monkeypatch, tmp_path, both, dlls, only('h264_amf')).run()
    assert [t[1] for t in pc.tests] == ['h264_nvenc'] * 4 + ['h264_amf'] and pc.processor_lines() == []
    pc = Pc(monkeypatch, tmp_path, both, dlls, only('libx264')).run()
    assert pc.tests == [('ddagrab', 'h264_nvenc', 100, 32)] * 2 + [
        ('ddagrab', 'h264_nvenc', 60, 24), ('ddagrab', 'h264_nvenc', 60, 16), ('ddagrab', 'h264_amf', 100, 32),
        ('ddagrab', 'libx264', 60, 16)]


# ---- an NVIDIA driver that is too old --------------------------------------------------------------------------

@kinds
@pytest.mark.parametrize('model', ['ZV901', 'ZV900'])
def test_a_gtx_10_card_gets_the_picture_from_the_processor(monkeypatch, tmp_path, up, model):
    pc = Pc(monkeypatch, tmp_path, GTX1060, NVENC_DLL, only('libx264', stderr=OLD_DRIVER), up).run(model=model)
    first = 'gfxcapture' if model == 'ZV900' and up else 'ddagrab'
    assert [t[:2] for t in pc.tests] == [(first, 'h264_nvenc'), ('ddagrab', 'libx264')]    # one refusal is enough
    assert pc.tests[1][2:] == (60, 16)
    assert what(pc.started[0]) == ('ddagrab', 'libx264', 60, 16)             # the session runs what was tested
    session, test = pc.started[0], pc.cmds[1]
    i, j = session.index('-c:v'), session.index('-flush_packets') + 2
    assert session[i:j] == test[i:j] == bridge.x264_encoder_args() and 'h264_amf' not in session
    assert pc.processor_lines() == [bridge.X264_TEXT % (60, 16)]             # one line, and no driver to install
    assert 'driver' not in ' '.join(pc.said)
    assert any('ddagrab + libx264.' in t for t in pc.said)
    assert any("'encoder': 'libx264'" in t and "'starting'" in t for t in pc.logged)


def test_a_card_that_gets_the_driver_hears_which_one(monkeypatch, tmp_path):
    pc = Pc(monkeypatch, tmp_path, RTX3060, NVENC_DLL, only('libx264', stderr=OLD_DRIVER)).run()
    assert len(pc.processor_lines()) == 1 and 'NVIDIA driver 610' in pc.processor_lines()[0]


def test_nothing_works_names_the_card_and_the_processor(monkeypatch, tmp_path):
    def says(capture, encoder, fps, mbps):
        return OLD_DRIVER if encoder == 'h264_nvenc' else NO_GRAB
    pc = Pc(monkeypatch, tmp_path, GTX1060, NVENC_DLL, says)
    text = pc.fails()
    assert [t[:2] for t in pc.tests] == [('ddagrab', 'h264_nvenc'), ('ddagrab', 'libx264'), ('gfxcapture', 'libx264')]
    assert 'GTX 1060' in text and 'The processor could not encode it either: [Parsed_ddagrab_0' in text
    assert text.count(bridge.ONLY_IDENTITY_SENT) == 1 and pc.order == ['test'] * 3 and pc.started == []


@needs_upstream
@pytest.mark.parametrize('stderr', ['', '[libx264 @ 000001f0a1b2c3d4] malloc of size 9 failed\n'])
def test_a_processor_that_fails_never_gets_the_advice_of_a_card(monkeypatch, tmp_path, stderr):
    """goggles-bridge builds the command as AMF and says "Check the AMD AMF driver" when it fails."""
    text = Pc(monkeypatch, tmp_path, INTEL, NO_DLL, lambda *a: stderr or ' ', UP).fails(model='ZV901')
    assert 'The encoder was the processor (libx264).' in text
    assert 'AMF' not in text and 'Update the NVIDIA driver' not in text and 'nvidia.com' not in text


# ---- the captures of the last step -----------------------------------------------------------------------------

def test_the_capture_that_gave_no_picture_comes_last(monkeypatch, tmp_path):
    def says(capture, encoder, fps, mbps):
        return NO_GRAB if capture == 'ddagrab' else None if encoder == 'libx264' else CANNOT
    pc = Pc(monkeypatch, tmp_path, RTX3060, NVENC_DLL, says).run()
    assert [t for t in pc.tests if t[1] == 'libx264'] == [('gfxcapture', 'libx264', 60, 16)]
    assert pc.tests.index(('gfxcapture', 'libx264', 60, 16)) == len(pc.tests) - 1


def test_the_persons_choices_are_kept(monkeypatch, tmp_path):
    pc = Pc(monkeypatch, tmp_path, GTX1060, NVENC_DLL, only('libx264', stderr=OLD_DRIVER))
    pc.run('--capture=gfxcapture', '--bridge-bitrate-mbps=8')
    assert pc.tests[-1] == ('gfxcapture', 'libx264', 60, 8)
    pc = Pc(monkeypatch, tmp_path, GTX1060, NVENC_DLL, only('libx264', stderr=OLD_DRIVER))
    text = pc.fails('--encoder=nvenc')
    assert {t[1] for t in pc.tests} == {'h264_nvenc'} and bridge.X264_CHOSEN_TEXT % 'nvenc' in text


# ---- Intel only, and an AMD card without its driver ------------------------------------------------------------

@kinds
@pytest.mark.parametrize('model', ['ZV901', 'ZV900', None])
def test_an_intel_only_pc_goes_to_the_processor_at_once(monkeypatch, tmp_path, up, model):
    pc = Pc(monkeypatch, tmp_path, INTEL, NO_DLL, only('libx264'), up).run(model=model)
    assert pc.tests == [('ddagrab', 'libx264', 60, 16)] and what(pc.started[0]) == pc.tests[0]
    assert pc.processor_lines() == [bridge.X264_TEXT % (60, 16)] and pc.order == ['test', 'engine']


def test_an_intel_only_pc_with_a_left_over_nvidia_driver_too(monkeypatch, tmp_path):
    pc = Pc(monkeypatch, tmp_path, INTEL, NVENC_DLL, only('libx264')).run()
    assert [t[1] for t in pc.tests] == ['h264_nvenc'] * 4 + ['libx264']


def test_an_amd_card_without_its_driver_hears_about_the_driver(monkeypatch, tmp_path):
    pc = Pc(monkeypatch, tmp_path, RADEON, NO_DLL, only('libx264')).run()
    assert pc.processor_lines() == [bridge.X264_TEXT % (60, 16) + bridge.X264_AMD_ADVICE]


@pytest.mark.parametrize('dlls', [NO_DLL, NVENC_DLL])
def test_an_intel_only_pc_that_fails_hears_the_card_and_the_reason(monkeypatch, tmp_path, dlls):
    pc = Pc(monkeypatch, tmp_path, INTEL, dlls, lambda *a: NO_GRAB)
    text = pc.fails(model='ZV901')
    assert text.startswith('These goggles answered as DJI Goggles Integra (ZV901). This PC has no NVIDIA or AMD')
    assert 'Intel(R) UHD Graphics 630' in text and '(processor, libx264)' in text and 'Selected output not' in text
    assert 'only through' not in text and 'NVENC' not in text and text.count(bridge.ONLY_IDENTITY_SENT) == 1
    text = Pc(monkeypatch, tmp_path, INTEL, dlls, lambda *a: NO_GRAB).fails('--encoder=nvenc', model='ZV901')
    assert 'no NVIDIA or AMD' in text and bridge.X264_CHOSEN_TEXT % 'nvenc' in text


def test_a_capture_that_ends_later_does_not_blame_the_card(monkeypatch, tmp_path):
    pc = Pc(monkeypatch, tmp_path, INTEL, NO_DLL, only('libx264'))
    log = tmp_path / 'encoder.log'
    log.write_text('x\n', encoding='utf-8')

    def ends(engine):
        raise RuntimeError('Capture ended. See %s' % log)
    pc.script = ends
    assert 'video card' not in pc.fails()


def test_without_the_encoder_test_the_processor_is_used_directly(monkeypatch, tmp_path):
    pc = Pc(monkeypatch, tmp_path, INTEL, NO_DLL, lambda *a: pytest.fail('no test'))
    monkeypatch.setenv('SHRAMKO_BRIDGE_PREWARM', 'off')
    assert what(pc.run().started[0]) == ('ddagrab', 'libx264', 60, 16) and len(pc.processor_lines()) == 1


# ---- NVENC refuses the frames of gfxcapture --------------------------------------------------------------------

def _hybrid(capture, encoder, fps, mbps):
    return NO_DEVICE if (capture, encoder) == ('gfxcapture', 'h264_nvenc') else None


@needs_upstream
def test_goggles_2_on_a_hybrid_laptop_gets_ddagrab_on_the_same_card(monkeypatch, tmp_path):
    pc = Pc(monkeypatch, tmp_path, INTEL + RTX3060, NVENC_DLL, _hybrid, UP).run(model='ZV900')
    assert pc.tests == [('gfxcapture', 'h264_nvenc', 100, 32), ('ddagrab', 'h264_nvenc', 100, 32)]
    assert what(pc.started[0])[:2] == ('ddagrab', 'h264_nvenc') and pc.processor_lines() == []


def test_a_refused_gfxcapture_is_tried_with_ddagrab_before_the_card_is_given_up(monkeypatch, tmp_path):
    def make(up, opts, dll, ffmpeg):
        return REAL_MAKE(up, dict(opts, capture=opts.get('capture') or 'gfxcapture'), dll, ffmpeg)
    monkeypatch.setattr(bridge, 'make_settings', make)
    pc = Pc(monkeypatch, tmp_path, INTEL + RTX3060, NVENC_DLL, _hybrid).run()
    assert pc.tests == [('gfxcapture', 'h264_nvenc', 100, 32), ('ddagrab', 'h264_nvenc', 100, 32)]
    # ddagrab refused too: the same lower rates as ever, then the processor; "no encode device" proves nothing (on
    # gfxcapture it is the hybrid laptop's refusal), so the card is tested once more, and the fix already tried is not named
    pc = Pc(monkeypatch, tmp_path, INTEL + RTX3060, NVENC_DLL, only('libx264', stderr=NO_DEVICE)).run()
    assert [t[:2] for t in pc.tests] == [('gfxcapture', 'h264_nvenc')] + [('ddagrab', 'h264_nvenc')] * 3 + [
        ('ddagrab', 'libx264'), ('ddagrab', 'h264_nvenc')]
    assert pc.processor_lines() == [bridge.X264_TEXT % (60, 16) + bridge.X264_AGAIN_ADVICE]
    # the person's own --capture=gfxcapture stays, and the error names the fix as before lane 186 (review H1): the card
    # encodes with ddagrab, so the processor would hide that on every start
    pc = Pc(monkeypatch, tmp_path, INTEL + RTX3060, NVENC_DLL, _hybrid)
    text = pc.fails('--capture=gfxcapture')
    assert pc.tests == [('gfxcapture', 'h264_nvenc', 100, 32)] and 'Start the program again with --capture=ddagrab' in text


@pytest.mark.parametrize('stderr, fix', [(NO_DDAGRAB, bridge.NO_CAPTURE_TEXT % ('ddagrab', 'gfxcapture')),
                                         (NO_NVENC, bridge.NO_ENCODER_TEXT % ('NVIDIA NVENC', 'amf'))],
                         ids=['no ddagrab', 'no nvenc'])
def test_an_ffmpeg_without_the_capture_or_the_encoder_names_the_fix_not_the_processor(monkeypatch, tmp_path, stderr, fix):
    """Review H1: the base said what to do; libx264 would put a card that can encode on the processor at every start."""
    pc = Pc(monkeypatch, tmp_path, RTX3060, NVENC_DLL, lambda *a: stderr)
    text = pc.fails()
    assert fix in text and pc.tests == [('ddagrab', 'h264_nvenc', 100, 32)] and pc.processor_lines() == []


# ---- a short failure keeps no healthy card on the processor (review H2, M1) ------------------------------------

def _first(n, stderr):
    seen = []

    def says(capture, encoder, fps, mbps):
        seen.append(encoder)
        return stderr if len(seen) <= n else None
    return says


@pytest.mark.parametrize('stderr', [NO_GRAB, TIMEOUT], ids=['no picture', 'timed out'])
def test_a_screen_that_comes_back_gets_the_card_not_the_processor(monkeypatch, tmp_path, stderr):
    pc = Pc(monkeypatch, tmp_path, RTX3060, NVENC_DLL, _first(5, stderr)).run()
    assert [t[1] for t in pc.tests][-2:] == ['libx264', 'h264_nvenc']       # the card once more after the processor
    assert what(pc.started[0])[:3] == ('ddagrab', 'h264_nvenc', 100) and pc.processor_lines() == []
    assert pc.waited == [] and any('it is tested again' in t for t in pc.logged)


def test_the_card_is_tested_again_with_the_capture_that_works(monkeypatch, tmp_path):
    """ddagrab gives no picture at all; gfxcapture timed out at first (a still screen) and then works: the card's second
    test uses gfxcapture, the one the processor's test just proved."""
    seen = []

    def says(capture, encoder, fps, mbps):
        if capture == 'ddagrab':
            return NO_GRAB
        seen.append(encoder)
        return TIMEOUT if len(seen) == 1 else None
    pc = Pc(monkeypatch, tmp_path, RTX3060, NVENC_DLL, says).run()
    assert pc.tests[-2:] == [('gfxcapture', 'libx264', 60, 16), ('gfxcapture', 'h264_nvenc', 100, 32)]
    assert what(pc.started[0])[:2] == ('gfxcapture', 'h264_nvenc') and pc.processor_lines() == []


def test_a_card_that_never_gets_a_picture_is_tested_a_few_times_then_the_window_says_the_truth(monkeypatch, tmp_path):
    """Delta review D2: the screen lost again in the card's second test is no verdict either."""
    pc = Pc(monkeypatch, tmp_path, RTX3060, NVENC_DLL, only('libx264', stderr=NO_GRAB)).run()
    assert [t[1] for t in pc.tests][-4:] == ['libx264'] + ['h264_nvenc'] * bridge.CARD_RETESTS
    assert what(pc.started[0])[1] == 'libx264' and pc.waited == [bridge.CAPTURE_WAIT_S] * (bridge.CARD_RETESTS - 1)
    assert pc.processor_lines() == [bridge.X264_TEXT % (60, 16) + bridge.X264_AGAIN_ADVICE]   # the next Start: the card


def test_a_screen_lost_again_in_the_second_test_still_gets_the_card(monkeypatch, tmp_path):
    seen = []

    def says(capture, encoder, fps, mbps):
        if encoder == 'libx264':
            return None
        seen.append(encoder)
        return NO_GRAB if len(seen) <= 6 else None          # 5 tests of the ladder and the card's second test
    pc = Pc(monkeypatch, tmp_path, RTX3060, NVENC_DLL, says).run()
    assert what(pc.started[0])[1] == 'h264_nvenc' and pc.waited == [bridge.CAPTURE_WAIT_S]
    assert pc.processor_lines() == []


@pytest.mark.parametrize('name', sorted(NOT_PROOF))
def test_a_text_that_proves_nothing_gives_the_card_another_test(monkeypatch, tmp_path, name):
    """Lead's decision after the delta review: only proof keeps the card out; the next Start begins with the card."""
    stderr, advice = NOT_PROOF[name]
    pc = Pc(monkeypatch, tmp_path, RTX3060, NVENC_DLL, only('libx264', stderr=stderr)).run()
    assert [t[1] for t in pc.tests][-2:] == ['libx264', 'h264_nvenc'] and what(pc.started[0])[1] == 'libx264'
    words = bridge.X264_BUSY_ADVICE if advice == 'busy' else bridge.X264_AGAIN_ADVICE
    assert pc.processor_lines() == [bridge.X264_TEXT % (60, 16) + words]
    assert pc.waited == ([bridge.BUSY_WAIT_S] if advice == 'busy' else [])
    pc = Pc(monkeypatch, tmp_path, RTX3060, NVENC_DLL, _first(4, stderr)).run()        # gone by the second test
    assert what(pc.started[0])[:2] == ('ddagrab', 'h264_nvenc') and pc.processor_lines() == []


@pytest.mark.parametrize('name', sorted(PROOF))
def test_a_text_that_proves_the_card_cannot_goes_to_the_processor_without_more_tests(monkeypatch, tmp_path, name):
    pc = Pc(monkeypatch, tmp_path, RTX3060, NVENC_DLL, only('libx264', stderr=PROOF[name])).run()
    assert [t[1] for t in pc.tests][-1] == 'libx264' and pc.tests.count(pc.tests[-1]) == 1 and pc.waited == []
    assert pc.processor_lines() == [bridge.X264_TEXT % (60, 16)]


AMF_FAILED = '[h264_amf @ 01] CreateComponent(AMFVideoEncoderVCE_AVC) failed with error 30\n'
NO_AMF = '[h264_amf @ 01] DLL amfrt64.dll failed to open\n'
BOTH = {'nvenc': True, 'amf': True}


def test_proof_about_the_nvidia_card_says_nothing_about_the_amd_card(monkeypatch, tmp_path):
    """Review N1: an old NVIDIA card beside a healthy AMD card whose one test failed: the AMD card is tested again."""
    seen = []

    def says(capture, encoder, fps, mbps):
        seen.append(encoder)
        return (OLD_DRIVER if encoder == 'h264_nvenc' else
                AMF_FAILED if encoder == 'h264_amf' and seen.count('h264_amf') == 1 else None)
    pc = Pc(monkeypatch, tmp_path, GTX1060 + RADEON, BOTH, says).run()
    assert [t[1] for t in pc.tests][-2:] == ['libx264', 'h264_amf'] and what(pc.started[0])[1] == 'h264_amf'
    assert pc.processor_lines() == []
    pc = Pc(monkeypatch, tmp_path, GTX1060 + RADEON, BOTH, lambda capture, encoder, fps, mbps:
            OLD_DRIVER if encoder == 'h264_nvenc' else None if encoder == 'libx264' else AMF_FAILED).run()
    assert [t[1] for t in pc.tests][-2:] == ['libx264', 'h264_amf'] and what(pc.started[0])[1] == 'libx264'
    assert pc.processor_lines() == [bridge.X264_TEXT % (60, 16) + bridge.X264_AGAIN_ADVICE]


def test_proof_about_the_amd_card_says_nothing_about_the_nvidia_card(monkeypatch, tmp_path):
    """The mirror of N1: a healthy NVIDIA card failed with words that prove nothing; the AMD card cannot."""
    seen = []

    def says(capture, encoder, fps, mbps):
        seen.append(encoder)
        return NO_AMF if encoder == 'h264_amf' else None if 'libx264' in seen else AMF_FAILED.replace('amf', 'nvenc')
    pc = Pc(monkeypatch, tmp_path, RTX3060 + RADEON, BOTH, says).run()
    assert 'h264_amf' in [t[1] for t in pc.tests] and [t[1] for t in pc.tests][-2:] == ['libx264', 'h264_nvenc']
    assert what(pc.started[0])[1] == 'h264_nvenc' and pc.processor_lines() == []


def test_both_cards_unproved_both_get_their_further_test(monkeypatch, tmp_path):
    seen = []

    def says(capture, encoder, fps, mbps):
        seen.append(encoder)
        if encoder == 'h264_nvenc':
            return AMF_FAILED.replace('amf', 'nvenc')
        return None if encoder == 'libx264' or 'libx264' in seen else AMF_FAILED
    pc = Pc(monkeypatch, tmp_path, RTX3060 + RADEON, BOTH, says).run()
    assert [t[1] for t in pc.tests][-3:] == ['libx264', 'h264_nvenc', 'h264_amf']
    assert what(pc.started[0])[1] == 'h264_amf' and pc.processor_lines() == []


def test_a_video_card_of_unknown_maker_is_no_proof_that_nvidia_is_absent(monkeypatch, tmp_path):
    """absent_encoders: an unknown name in the list may be the NVIDIA card, so its failure proves nothing."""
    pc = Pc(monkeypatch, tmp_path, [('Microsoft Basic Display Adapter', 'unknown')], NVENC_DLL,
            only('libx264', stderr='[h264_nvenc @ 01] something new\n')).run()
    assert [t[1] for t in pc.tests][-2:] == ['libx264', 'h264_nvenc']
    assert pc.processor_lines() == [bridge.X264_TEXT % (60, 16) + bridge.X264_AGAIN_ADVICE]


def test_a_busy_card_on_a_saved_gfxcapture_is_busy_not_a_hybrid_laptop(monkeypatch, tmp_path):
    """Delta review D5: the session limit says OpenEncodeSessionEx failed like a hybrid laptop's refusal."""
    pc = Pc(monkeypatch, tmp_path, RTX3060, NVENC_DLL, only('libx264', stderr=NVENC_BUSY)).run('--capture=gfxcapture')
    assert pc.tests[-2:] == [('gfxcapture', 'libx264', 60, 16), ('gfxcapture', 'h264_nvenc', 100, 32)]
    assert pc.processor_lines() == [bridge.X264_TEXT % (60, 16) + bridge.X264_BUSY_ADVICE]
    pc = Pc(monkeypatch, tmp_path, RTX3060, NVENC_DLL, _first(1, NVENC_BUSY)).run('--capture=gfxcapture')
    assert what(pc.started[0])[:2] == ('gfxcapture', 'h264_nvenc') and pc.waited == [bridge.BUSY_WAIT_S]


def test_an_intel_only_pc_with_a_left_over_driver_and_a_saved_gfxcapture_gets_a_picture(monkeypatch, tmp_path):
    """Delta review D3: no NVIDIA card, so NVENC's refusal names no fix for this PC: the processor encodes."""
    pc = Pc(monkeypatch, tmp_path, INTEL, NVENC_DLL, only('libx264', stderr=NO_DEVICE)).run('--capture=gfxcapture')
    assert pc.tests == [('gfxcapture', 'h264_nvenc', 100, 32), ('gfxcapture', 'libx264', 60, 16)]
    assert what(pc.started[0])[1] == 'libx264' and pc.processor_lines() == [bridge.X264_TEXT % (60, 16)]


def _longest(capture, encoder, fps, mbps):
    return None if (encoder, capture) == ('libx264', 'ddagrab') else TIMEOUT       # every test to its time limit


# tests and waits of the longest start per kind: each test can take up to PREWARM_TIMEOUT_S
LONGEST = {'passes': (None, GTX1060, lambda *a: None, 1, []),
           'cannot (old driver)': (None, GTX1060, only('libx264', stderr=OLD_DRIVER), 2, []),
           'unknown': (None, RTX3060, only('libx264', stderr='[h264_nvenc @ 01] something new\n'), 6, []),
           'busy': (None, RTX3060, only('libx264', stderr=NVENC_BUSY), 6, [2.0]),
           'capture': (None, RTX3060, _longest, 9, [1.0, 1.0])}


@pytest.mark.parametrize('name', sorted(LONGEST))
def test_the_longest_start_of_each_kind(monkeypatch, tmp_path, name):
    _, cards, says, count, waits = LONGEST[name]
    pc = Pc(monkeypatch, tmp_path, cards, NVENC_DLL, says).run()
    assert (len(pc.tests), pc.waited) == (count, waits), (name, pc.tests)


def test_a_busy_nvenc_is_asked_again_after_a_short_wait(monkeypatch, tmp_path):
    pc = Pc(monkeypatch, tmp_path, RTX3060, NVENC_DLL, _first(4, NVENC_BUSY)).run()
    assert pc.waited == [bridge.BUSY_WAIT_S] and what(pc.started[0])[:2] == ('ddagrab', 'h264_nvenc')
    assert pc.processor_lines() == []
    pc = Pc(monkeypatch, tmp_path, RTX3060, NVENC_DLL, only('libx264', stderr=NVENC_BUSY)).run()
    assert pc.waited == [bridge.BUSY_WAIT_S] and what(pc.started[0])[1] == 'libx264'
    assert pc.processor_lines() == [bridge.X264_TEXT % (60, 16) + bridge.X264_BUSY_ADVICE]   # the next Start tries again


def test_a_card_that_really_cannot_is_not_asked_again(monkeypatch, tmp_path):
    pc = Pc(monkeypatch, tmp_path, GTX1060, NVENC_DLL, only('libx264', stderr=OLD_DRIVER)).run()
    assert [t[1] for t in pc.tests] == ['h264_nvenc', 'libx264'] and pc.waited == []


def test_a_restart_of_the_capture_stays_on_the_processor(monkeypatch, tmp_path):
    """Review L1: goggles-bridge starts the encoder again after the picture was on (B-082); it is libx264 again."""
    pc = Pc(monkeypatch, tmp_path, INTEL, NO_DLL, only('libx264'))

    def restart(engine):
        engine.kw['process_factory'](pc.up.engine.encoder_command(engine.settings), stdout=subprocess.PIPE)
    pc.script = restart
    pc.run()
    assert len(pc.started) == 2 and [what(c)[1] for c in pc.started] == ['libx264', 'libx264']
    assert pc.started[1] == pc.started[0]


def test_frames_over_the_limit_on_the_processor_ask_for_a_report_not_a_bitrate(monkeypatch, tmp_path):
    pc = Pc(monkeypatch, tmp_path, INTEL, NO_DLL, only('libx264'))

    def oversize(engine):
        raise RuntimeError('2 frames exceed the size limit of 56000 bytes')
    pc.script = oversize
    text = pc.fails()
    assert text == bridge.X264_SIZE_TEXT % '2 frames exceed the size limit of 56000 bytes' and '--bridge' not in text


# ---- the command -----------------------------------------------------------------------------------------------

@needs_upstream
@pytest.mark.parametrize('mode', ['new', '160'])
@pytest.mark.parametrize('capture', bridge.CAPTURES)
def test_the_libx264_command(capture, mode):
    s = bridge.x264_settings(UP, {}, 'x.dll', 'ffmpeg.exe', capture)
    cmd = bridge.check_settings(UP, s, mode)

    def option(name):
        assert cmd.count(name) == 1, name
        return cmd[cmd.index(name) + 1]
    assert (option('-c:v'), option('-preset'), option('-tune')) == ('libx264', 'ultrafast', 'zerolatency')
    assert option('-profile:v') == 'high'
    assert option('-bf') == '0' and option('-refs') == '1' and option('-g') == '60'
    assert int(option('-bufsize')) == 384_000 <= bridge.MAX_VBV_BITS and option('-maxrate') == option('-b:v') == '16000000'
    params = dict(p.split('=') for p in option('-x264-params').split(':'))
    # one thread: one slice in every frame, as NVENC's keyframes (measured 22.12: n threads -> n slices in every frame);
    # 8x8dct: High, as the hardware encoders and the Goggles 3 route's x264
    assert params == {'aud': '1', 'repeat-headers': '1', 'scenecut': '0', 'threads': '1', '8x8dct': '1'}
    assert not [c for c in cmd if 'nvenc' in c or 'amf' in c or c in ('-intra-refresh', '-usage', '-max_au_size')]
    assert cmd[-6:] == ['-bsf:v', 'filter_units=remove_types=12', '-thread_queue_size', '1', '-f', 'avi', 'pipe:1'][-6:]
    text = ' '.join(cmd)
    assert 'hwdownload' in text and (capture + '=') in text          # the picture leaves the card before the encoder


def test_idrs_at_the_start_then_one_a_second():
    expr = bridge.x264_keyframe_expr(60)
    assert expr == 'expr:lt(n,18)*not(mod(n,6))+not(mod(n,60))'
    got = [n for n in range(200) if (n < 18 and n % 6 == 0) or n % 60 == 0]
    assert got == [0, 6, 12, 60, 120, 180]


@needs_upstream
def test_the_contract_still_refuses_an_uncapped_or_foreign_command(monkeypatch):
    s = bridge.x264_settings(UP, {}, 'x.dll', 'ffmpeg.exe', 'ddagrab')
    real = bridge.x264_encoder_args
    for change in (['-bufsize', str(bridge.MAX_VBV_BITS + 1)], ['-bf', '2'], ['-force_key_frames', 'expr:0'],
                   ['-c:v', 'h264_mf']):
        def broken(*a, change=change, **k):
            args = real(*a, **k)
            args[args.index(change[0]) + 1] = change[1]
            return args
        monkeypatch.setattr(bridge, 'x264_encoder_args', broken)
        with pytest.raises(bridge.BridgeError, match='refused'):
            bridge.check_settings(UP, s, 'new')


# ---- the run log -----------------------------------------------------------------------------------------------

def _encoder_lines(logged):
    return [t[len('bridge path: encoder log | '):] for t in logged if t.startswith('bridge path: encoder log | ')]


def test_the_run_log_has_the_cause_of_a_refusal(monkeypatch, tmp_path):
    pc = Pc(monkeypatch, tmp_path, GTX1060, NVENC_DLL, only('libx264', stderr=OLD_DRIVER)).run()
    assert _encoder_lines(pc.logged) == OLD_DRIVER.splitlines()              # the first line and the last one
    # the same failure at other numbers is said once
    pc = Pc(monkeypatch, tmp_path, RTX3060, NVENC_DLL, only('libx264', stderr=CANNOT)).run()
    assert _encoder_lines(pc.logged) == CANNOT.splitlines() + ['the same as in test 1'] * 3


def test_a_long_output_keeps_both_ends_whole_and_masked(monkeypatch, tmp_path):
    home = 'C:\\Users\\Jan Kowalski\\AppData\\Local\\ShramkoGogglesLink\\ffmpeg.exe'
    rows = ['[in#0 @ 0000021f] cause first: %s could not be read' % home]
    rows += ['[vf#0:0 @ 0000021f] line %d' % n for n in range(60)]
    rows += ['x' * 960 + ' ' + home + ' on JAN-PC']                          # the report cuts lines at 1000 characters
    pc = Pc(monkeypatch, tmp_path, RTX3060, NVENC_DLL, only('libx264', stderr='\n'.join(rows) + '\n')).run()
    got = _encoder_lines(pc.logged)[:20]
    assert got[0] == rows[0] and rows[-1] in got and '... 44 more lines ...' in got
    run_log = tmp_path / 'run-20261221-190000.log'
    run_log.write_text('\n'.join(pc.logged) + '\n', encoding='utf-8')
    ctx = feedback.make_ctx(env={'USERNAME': 'jan', 'USERPROFILE': 'C:\\Users\\Jan Kowalski'},
                            full_name='Jan Kowalski', hostname='JAN-PC')
    lines = feedback.collect(run_log, 'error', release='1.8.6', ctx=ctx).groups[1]['runLog']
    report = '\n'.join(lines)
    assert 'cause first: ' in report and 'x' * 900 in report
    for private in ('Kowal', 'Jan', 'JAN-PC', 'Users'):
        assert private not in report, private


def test_the_session_log_keeps_the_start_of_the_last_ffmpeg(tmp_path):
    log = tmp_path / 'bridge-1.encoder-1.log'
    old = 'words of an ffmpeg that is gone\n' * 40
    cause = ['[h264_nvenc @ 0001] the cause', "Input #0, lavfi, from 'ddagrab=0'"]
    progress = 'frame= 3284 fps= 76 q=23.0 size=90000KiB\n' * 3000
    end = ['last %d' % n for n in range(3)]
    log.write_text(old + '\n'.join(cause) + '\n' + progress + '\n'.join(end) + '\n', encoding='utf-8', newline='')
    said = []
    bridge.log_encoder_tail('Capture ended. See %s' % log, said.append, len(old))
    got = _encoder_lines(said)
    assert got[:2] == cause and got[-3:] == end and 'gone' not in ' '.join(got)
    # a short log is said once, in its own order, and never from the middle of a line
    log.write_text('\n'.join(cause + end) + '\n', encoding='utf-8')
    said.clear()
    bridge.log_encoder_tail('Capture ended. See %s' % log, said.append)
    assert _encoder_lines(said) == cause + end
    log.write_text('a\n' + 'y' * 40_000 + '\nz\n', encoding='utf-8', newline='')
    assert bridge.encoder_log_head(str(log), []) == ['a']


# ---- the window ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize('want', [(None, None), ('driver', 610), ('amd', None), ('busy', None), ('again', None)],
                         ids=['plain', 'driver', 'amd', 'busy', 'again'])
def test_the_window_says_it_in_its_own_language(want):
    advice = {None: '', 'driver': bridge.X264_DRIVER_ADVICE % '610', 'amd': bridge.X264_AMD_ADVICE,
              'busy': bridge.X264_BUSY_ADVICE, 'again': bridge.X264_AGAIN_ADVICE}[want[0]]
    session = b006.S()
    ev = stream.Events(session, 'bridge')
    for _ in range(2):                                                       # once per session
        ev.line(bridge.X264_TEXT % (60, 16) + advice)
    notes = [p for name, p in session.got if name == 'notice']
    assert len(notes) == 1 and notes[0]['n'] == 60 and (notes[0]['advice'], notes[0]['need']) == want
    home = (ROOT / 'gui' / 'ui' / 'screens' / 'home.html').read_text(encoding='utf-8')
    assert 'id="home-pic-bridgecpu"' in home and "bridge_processor: ['home-pic-bridgecpu', 'home.bridge_processor']" in home
    for path in sorted((ROOT / 'gui' / 'ui' / 'i18n').glob('*.json')):
        table = json.loads(path.read_text(encoding='utf-8'))
        assert '{n}' in table['home.bridge_processor'] and '{need}' in table['home.bridge_processor_driver'], path.name
        assert not re.search(r'\{(?!n\}|need\})', table['home.bridge_processor_amd']), path.name
        assert table['home.bridge_processor_busy'] and '{' not in table['home.bridge_processor_busy'], path.name
        assert table['home.bridge_processor_again'] and '{' not in table['home.bridge_processor_again'], path.name


def test_the_words_of_the_line():
    assert 'graphics card could not encode' in bridge.X264_TEXT and 'processor does it now' in bridge.X264_TEXT
    assert 'may be slower' in bridge.X264_TEXT and 'may lose frames' in bridge.X264_TEXT and 'driver' not in bridge.X264_TEXT
    assert bridge.x264_advice([{'driver': '610'}], [], NO_DLL) == ''         # the cards could not be read: no advice


# ---- the processor's rate (lead 22.12): the highest one its own timing test holds with reserve ------------------

def test_the_rate_rule_and_its_thresholds():
    rate = bridge.x264_rate
    assert [rate(ms) for ms in (5.0, 10.6, 10.7, 14.2, 14.3, 21.3, 80.0, None)] == [60, 60, 45, 45, 30, 30, 30, 30]
    assert rate(5.0, cap=45) == 45 and rate(5.0, cap=30) == 30 and rate(12.0, cap=100) == 45   # the person's: never raised
    assert rate(5.0, cap=20) == 30                                   # below every rate: the lowest


@kinds
@pytest.mark.parametrize('ms, fps, mbps', [(8.0, 60, 16), (12.0, 45, 12), (20.0, 30, 8), (None, 30, 8)])
def test_the_processor_streams_at_the_rate_its_timing_test_holds(monkeypatch, tmp_path, up, ms, fps, mbps):
    pc = Pc(monkeypatch, tmp_path, INTEL, NO_DLL, only('libx264'), up)
    pc.speed = ms                                    # 20 ms: this PC made half as fast (status file)
    pc.run(model='ZV901')
    assert pc.tests == [('ddagrab', 'libx264', 60, 16)] and pc.timed == [16]          # one test, one timing
    assert pc.processor_lines() == [bridge.X264_TEXT % (fps, mbps)]
    cmd, text = pc.started[0], ' '.join(pc.started[0])
    assert 'framerate=%d' % fps in text and (fps == 60 or 'framerate=60' not in text)    # fewer pictures are taken
    assert (cmd[cmd.index('-g') + 1], cmd[cmd.index('-b:v') + 1], cmd[cmd.index('-bufsize') + 1]) == (
        str(fps), str(mbps * 1_000_000), '384000')                                   # a frame keeps its 60 fps size
    assert sum('timing test took' in x and 'encodes at %d fps' % fps in x for x in pc.logged) == 1


@kinds
def test_a_card_that_encodes_is_never_timed(monkeypatch, tmp_path, up):
    monkeypatch.setattr(bridge, 'make_settings', _for_dll(NVENC_DLL))
    pc = Pc(monkeypatch, tmp_path, RTX3060, NVENC_DLL, lambda *a: None, up).run()
    assert pc.timed == [] and len(pc.tests) == 1 and 'libx264' not in pc.started[0]


def test_a_card_that_passes_its_further_test_is_not_timed(monkeypatch, tmp_path):
    seen = []

    def says(capture, encoder, fps, mbps):            # busy until the processor passed, then free again
        seen.append(encoder)
        return None if 'libx264' in seen else NVENC_BUSY
    pc = Pc(monkeypatch, tmp_path, RTX3060, NVENC_DLL, says).run()
    assert pc.tests[-2][1] == 'libx264' and pc.timed == [] and 'h264_nvenc' in pc.started[0]


@pytest.mark.skipif(UP is None, reason='goggles-bridge not found')
@pytest.mark.parametrize('capture', ['ddagrab', 'gfxcapture'])
def test_goggles_bridge_capture_follows_the_processor_rate(capture):
    s = bridge.x264_settings(UP, dict(fps=None, bitrate_mbps=None, capture=None, encoder=None), 'x.dll', 'ffmpeg.exe',
                             capture)
    object.__setattr__(s, 'x264_fps', 30)
    for mode in ('new', '160'):
        cmd = bridge.bridge_command(UP.engine.encoder_command(s), s, mode)
        text = ' '.join(cmd)
        assert cmd[cmd.index('-g') + 1] == '30' and cmd[cmd.index('-b:v') + 1] == '8000000'
        if capture == 'ddagrab':
            assert 'framerate=30' in text and 'framerate=60' not in text
        else:
            assert '+1/30,' in text and 'N/(30*TB)' in text and cmd[cmd.index('-r') + 1] == '30'
            assert '+1/60' not in text and 'N/(60*TB)' not in text and 'max_framerate=1000' in text


def test_the_timing_test_command_and_its_reading():
    seen = []

    def run(cmd, **kw):
        seen.append((cmd, kw))
        return subprocess.CompletedProcess(cmd, 0, '', 'frame=   60\nbench: utime=0.700s stime=0.020s rtime=0.594s\n')
    assert bridge.x264_speed('ff.exe', 16, run=run) == 9.9
    cmd, kw = seen[0]
    assert cmd[:2] == ['ff.exe', '-hide_banner'] and '-benchmark' in cmd and bridge.X264_TEST_SOURCE in cmd
    assert cmd[cmd.index('-c:v'):-3] == bridge.x264_encoder_args(60, 16) and cmd[-3:] == ['-f', 'null', '-']
    assert kw['timeout'] == bridge.X264_TEST_TIMEOUT_S and 'noise=' in bridge.X264_TEST_SOURCE
    assert bridge.x264_speed('ff.exe', run=lambda c, **k: subprocess.CompletedProcess(c, 1, '', 'rtime=0.5s')) is None

    def late(c, **k):
        raise subprocess.TimeoutExpired(c, 10)

    def gone(c, **k):
        raise OSError('no exe')
    assert bridge.x264_speed('ff.exe', run=late) is None and bridge.x264_speed('ff.exe', run=gone) is None


# ---- what the window says about the rate (review Delta 3 E4, E6); the live run's switch ------------------------

@kinds
@pytest.mark.parametrize('argv, ms, env, fps, mbps', [((), 20.0, None, 30, 8), ((), None, None, 30, 8),
                                                      (('--fps=60',), 12.0, None, 45, 12), ((), 8.0, '45', 45, 12),
                                                      ((), 8.0, None, 60, 16)],
                         ids=['timing', 'unknown', 'user-set', 'switch', 'fast'])
def test_the_start_line_and_home_name_the_rate_that_is_sent(monkeypatch, tmp_path, up, argv, ms, env, fps, mbps):
    pc = Pc(monkeypatch, tmp_path, INTEL, NO_DLL, only('libx264'), up)
    pc.speed = ms
    if env:
        monkeypatch.setenv(bridge.X264_ENV, env)
    pc.run(*argv, model='ZV901')
    plan = [x for x in pc.said if ': picture at ' in x]
    assert len(plan) == 1 and ': picture at %d fps, %d Mbps, ddagrab + libx264.' % (fps, mbps) in plan[0], plan
    session = b006.S()
    ev = stream.Events(session, 'bridge')
    for line in pc.said:
        ev.line(line)
    assert ev._plan == ('ddagrab', 'libx264', fps)                     # Home: "ddagrab + libx264 · <fps> fps"
    assert 'framerate=%d' % fps in ' '.join(pc.started[0])


def test_the_driver_advice_stays_on_home_for_the_session():
    session = b006.S()
    ev = stream.Events(session, 'bridge')
    for line in (bridge.X264_TEXT % (45, 12) + bridge.X264_DRIVER_ADVICE % '610', bridge.X264_TEXT % (45, 12)):
        ev.line(line)
    notes = [p for name, p in session.got if name == 'notice']
    assert [(p['n'], p['advice'], p['need']) for p in notes] == [(45, 'driver', 610)]


def test_the_live_run_switch_reads_60_45_30_only():
    assert [bridge.x264_forced({bridge.X264_ENV: v}) for v in ('60', '45', ' 30 ', '')] == [60, 45, 30, None]
    assert bridge.x264_forced({}) is None
    for bad in ('50', 'x', '100'):
        with pytest.raises(bridge.BridgeError):
            bridge.x264_forced({bridge.X264_ENV: bad})


@kinds
@pytest.mark.parametrize('fps, mbps', [(60, 16), (45, 12), (30, 8)])
def test_the_switch_puts_the_processor_on_at_its_rate_on_a_card_pc(monkeypatch, tmp_path, up, fps, mbps):
    monkeypatch.setattr(bridge, 'make_settings', _for_dll(NVENC_DLL))
    pc = Pc(monkeypatch, tmp_path, RTX3060, NVENC_DLL, lambda *a: None, up)
    monkeypatch.setenv(bridge.X264_ENV, str(fps))
    pc.run(model='ZV901')
    assert [t[1] for t in pc.tests] == ['libx264'] and pc.timed == []          # no card test, no timing
    assert pc.processor_lines()[0].startswith(bridge.X264_TEXT % (fps, mbps))
    assert 'framerate=%d' % fps in ' '.join(pc.started[0])
