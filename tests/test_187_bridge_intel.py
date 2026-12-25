"""Lane 187-small, item 6, Goggles 2 / Integra route: Intel Quick Sync takes the processor's place only when it encodes this
screen and is not slower than the processor in rate and in delay; in every other case the run is the one of 1.8.6.

Fakes: the rig of tests/test_bridge_186_x264.py, and a stand-in encoder process for the delay test. goggles-bridge's own
command where it is fetched. No Intel card, no ffmpeg run, no goggles.
"""
import queue
import types

import pytest
import test_bridge_186_x264 as x186

bridge, UP, needs_upstream, kinds = x186.bridge, x186.UP, x186.needs_upstream, x186.kinds
INTEL, GTX1060, RTX3060 = x186.INTEL, x186.GTX1060, x186.RTX3060
NO_DLL, NVENC_DLL, CANNOT = x186.NO_DLL, x186.NVENC_DLL, x186.CANNOT
NAME = 'Intel Quick Sync'

QUICK = dict(p50=6.0, p95=9.0, largest=47_000, count=75)
PROCESSOR = dict(p50=13.8, p95=14.6, largest=40_310, count=75)
QUEUED = dict(QUICK, p50=300.0, p95=310.0)       # goggles-bridge issue #63: the picture is there, 300 ms late


def works(*encoders):
    return lambda capture, encoder, fps, mbps: None if encoder in encoders else CANNOT


def pc_with(monkeypatch, tmp_path, cards=INTEL, dlls=NO_DLL, says=None, up=None, ms=6.0, delay=QUICK, processor=PROCESSOR,
            processor_ms=8.0):
    pc = x186.Pc(monkeypatch, tmp_path, cards, dlls, says or works('libx264', 'h264_qsv'), up)
    pc.measured = []
    monkeypatch.setattr(bridge, 'x264_speed', lambda ffmpeg, mbps=16, args=None, **k: ms if args else processor_ms)
    intel = getattr(bridge, 'bridge_intel', None)          # getattr: the negative control runs on the old code
    if intel is not None:
        monkeypatch.setattr(intel, 'made_pictures', lambda *a, **k: [b'picture'])

        def measure(ffmpeg, args, fps, made, **kw):
            pc.measured.append((args[args.index('-c:v') + 1], fps))
            return delay if 'h264_qsv' in args else processor
        monkeypatch.setattr(intel, 'delay', measure)
    return pc


def encoder_of(cmd):
    return cmd[cmd.index('-c:v') + 1]


# ---- Intel is used when it is not slower ------------------------------------------------------------------------

@kinds
@pytest.mark.parametrize('model', ['ZV901', 'ZV900'])
def test_an_intel_pc_encodes_with_intel_when_it_is_quicker(monkeypatch, tmp_path, up, model):
    pc = pc_with(monkeypatch, tmp_path, up=up).run(model=model)
    cmd = pc.started[0]
    assert encoder_of(cmd) == 'h264_qsv' and '-filter_complex' in cmd and 'lavfi' not in cmd        # both models: one graph
    option = {k: cmd[cmd.index(k) + 1] for k in ('-async_depth', '-bf', '-refs', '-aud', '-bufsize', '-maxrate', '-g')}
    assert option == {'-async_depth': '1', '-bf': '0', '-refs': '1', '-aud': '1', '-bufsize': '384000',
                      '-maxrate': '16000000', '-g': '60'}
    assert int(option['-bufsize']) <= bridge.MAX_VBV_BITS
    assert cmd[cmd.index('-force_key_frames') + 1] == bridge.x264_keyframe_expr(60)                # a key picture a second
    assert pc.measured == [('libx264', 60), ('h264_qsv', 60)]
    assert bridge.INTEL_TEXT % (60, 16) in pc.said and pc.processor_lines() == []
    assert any(', ddagrab + qsv' in t for t in pc.said)
    assert [c for c in pc.intel if encoder_of(c) == 'h264_qsv' and '-frames:v' in c]               # its own test came first


def test_an_old_nvidia_card_next_to_intel_keeps_the_driver_advice(monkeypatch, tmp_path):
    says = lambda capture, encoder, fps, mbps: x186.OLD_DRIVER if encoder == 'h264_nvenc' else None  # noqa: E731
    pc = pc_with(monkeypatch, tmp_path, RTX3060 + INTEL, NVENC_DLL, says).run()
    assert encoder_of(pc.started[0]) == 'h264_qsv'
    assert bridge.INTEL_TEXT % (60, 16) + bridge.X264_DRIVER_ADVICE % '610' in [t.replace('610.00', '610') for t in pc.said]


# ---- in every other case the processor streams, as in 1.8.6 ------------------------------------------------------

SLOWER = {
    '300 ms behind': dict(delay=QUEUED),
    'worse only at its worst': dict(delay=dict(QUICK, p95=14.7)),
    'worse only as a rule': dict(delay=dict(QUICK, p50=13.9, p95=14.0)),
    'fewer pictures a second': dict(ms=12.0),
    'a picture over the limit': dict(delay=dict(QUICK, largest=56_001)),
    'its delay not measured': dict(delay=None),
    'the processor not measured': dict(processor=None),
    'it does not encode': dict(says=works('libx264')),
}


@kinds
@pytest.mark.parametrize('case', SLOWER, ids=list(SLOWER))
def test_the_processor_stays_when_intel_is_not_better(monkeypatch, tmp_path, up, case):
    pc = pc_with(monkeypatch, tmp_path, up=up, **SLOWER[case]).run(model='ZV901')
    assert encoder_of(pc.started[0]) == 'libx264' and pc.processor_lines() == [bridge.X264_TEXT % (60, 16)]
    assert sum('%s is not used' % NAME in t for t in pc.logged) == 1
    without = pc_with(monkeypatch, tmp_path, cards=GTX1060, up=up).run(model='ZV901')              # a PC without Intel
    assert without.intel == [] and without.started == pc.started


def test_a_slow_processor_loses_to_an_intel_that_holds_60(monkeypatch, tmp_path):
    pc = pc_with(monkeypatch, tmp_path, processor_ms=20.0, processor=dict(PROCESSOR, p50=24.0, p95=30.0)).run()
    assert encoder_of(pc.started[0]) == 'h264_qsv' and pc.measured == [('libx264', 30), ('h264_qsv', 60)]
    assert bridge.INTEL_TEXT % (60, 16) in pc.said


def test_a_card_that_encodes_never_meets_intel(monkeypatch, tmp_path):
    monkeypatch.setattr(bridge, 'make_settings', x186._for_dll(NVENC_DLL))
    pc = pc_with(monkeypatch, tmp_path, RTX3060 + INTEL, NVENC_DLL, lambda *a: None).run()
    assert encoder_of(pc.started[0]) == 'h264_nvenc' and pc.intel == [] and pc.measured == [] and len(pc.tests) == 1


def test_the_processor_switch_of_the_live_run_keeps_the_processor(monkeypatch, tmp_path):
    pc = pc_with(monkeypatch, tmp_path)
    monkeypatch.setenv('SHRAMKO_BRIDGE_X264', '60')
    pc.run()
    assert encoder_of(pc.started[0]) == 'libx264' and pc.intel == []


# ---- chosen by hand ----------------------------------------------------------------------------------------------

@kinds
@pytest.mark.parametrize('word', ['qsv', 'h264_qsv'])
def test_intel_chosen_by_hand_is_used_without_a_comparison(monkeypatch, tmp_path, up, word):
    pc = pc_with(monkeypatch, tmp_path, up=up, delay=QUEUED)
    pc.argv = ()
    pc.run('--encoder=%s' % word)
    assert encoder_of(pc.started[0]) == 'h264_qsv' and pc.measured == [] and pc.processor_lines() == []


def test_intel_chosen_by_hand_is_not_replaced_when_it_fails(monkeypatch, tmp_path):
    text = pc_with(monkeypatch, tmp_path, says=works('libx264')).fails('--encoder=qsv')
    assert NAME in text and 'chosen by hand (--encoder=qsv)' in text and 'NVIDIA or AMD' not in text


# ---- the command -------------------------------------------------------------------------------------------------

@needs_upstream
@pytest.mark.parametrize('mode', ['new', '160'])
@pytest.mark.parametrize('capture', ['ddagrab', 'gfxcapture'])
def test_no_queue_between_the_screen_and_the_encoder(mode, capture):
    """goggles-bridge 022bc62 and 83cafdb: with a lavfi input a slow download fills FFmpeg's queue and the delay grows."""
    s = bridge.intel_settings(UP, {}, 'x.dll', 'ffmpeg.exe', capture)
    cmd = bridge.check_settings(UP, s, mode)
    graph = cmd[cmd.index('-filter_complex') + 1]
    assert 'lavfi' not in cmd and '-vf' not in cmd and '-i' not in cmd and graph.startswith(capture + '=')
    assert cmd[cmd.index('-map') + 1] == '[v]' and graph.endswith('format=nv12[v]') and graph.count('hwdownload') == 1
    if capture == 'gfxcapture':                       # only the pictures that are sent are copied off the card
        assert graph.index('select=') < graph.index('hwdownload')
    assert not [c for c in cmd if 'amf' in c or 'nvenc' in c or c == '-usage']


@needs_upstream
def test_the_contract_refuses_a_changed_intel_command(monkeypatch):
    s = bridge.intel_settings(UP, {}, 'x.dll', 'ffmpeg.exe', 'ddagrab')
    real = bridge.intel_args
    for change in (['-bufsize', str(bridge.MAX_VBV_BITS + 1)], ['-bf', '2'], ['-force_key_frames', 'expr:0'],
                   ['-async_depth', '4'], ['-c:v', 'hevc_qsv']):
        def broken(*a, change=change, **k):
            args = real(*a, **k)
            args[args.index(change[0]) + 1] = change[1]
            return args
        monkeypatch.setattr(bridge, 'intel_args', broken)
        with pytest.raises(bridge.BridgeError, match='refused'):
            bridge.check_settings(UP, s, 'new')


# ---- the delay test itself ---------------------------------------------------------------------------------------

class Encoder:
    """A stand-in process: gives one picture back per picture taken, `keeps` pictures late; loses the last `loses`."""

    def __init__(self, keeps=0, loses=0):
        self.keeps, self.loses, self.taken, self.out = keeps, loses, 0, queue.Queue()
        self.stdin = types.SimpleNamespace(write=self.write, close=self.close)
        self.stdout = types.SimpleNamespace(read=lambda size: self.out.get(timeout=5))
        self.ended = None

    def give(self):
        self.out.put(b'\x00\x00\x00\x01\x09\xf0' + b'\x00\x00\x01\x65' + b'p' * 90)

    def write(self, picture):
        self.taken += 1
        if self.taken > self.keeps:
            self.give()

    def close(self):
        for _ in range(max(0, self.keeps - self.loses)):
            self.give()
        self.out.put(b'')

    def wait(self, timeout=None):
        self.ended = 0

    def poll(self):
        return self.ended

    def kill(self):
        self.ended = 1
        self.out.put(b'')


def measured(**kw):
    return bridge.bridge_intel.delay('ffmpeg', ['-c:v', 'x'], 100, [b'a', b'b'], count=30,
                                     popen=lambda cmd, **k: Encoder(**kw))


def test_the_delay_shows_the_pictures_an_encoder_keeps_back():
    quick, slow = measured(), measured(keeps=3)
    assert quick['count'] == 30 and quick['largest'] == 100 and quick['p50'] < 5
    assert 25 < slow['p50'] < 45                      # three pictures at 100 a second: a test of the rate shows none of it
    assert measured(keeps=3, loses=1) is None         # a picture that never came is no result


def test_no_process_no_pictures_or_a_stop_is_no_result():
    delay = bridge.bridge_intel.delay

    def missing(cmd, **kw):
        raise OSError('no such file')
    assert delay('ffmpeg', [], 100, [b'a'], popen=missing) is None and delay('ffmpeg', [], 100, []) is None
    assert delay('ffmpeg', [], 100, [b'a'], popen=lambda cmd, **k: Encoder(), stopped=lambda: True) is None


def test_a_picture_that_comes_in_pieces_counts_from_its_last_one():
    aud = b'\x00\x00\x00\x01\x09'
    assert bridge.bridge_intel.arrivals([(1.0, aud + b'aa'), (2.0, b'aa' + aud[:2]), (3.0, aud[2:] + b'b')]) == [
        (2.0, 9), (3.0, 6)]
    assert bridge.bridge_intel.arrivals([]) == []
