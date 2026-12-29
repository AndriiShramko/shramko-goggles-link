"""Lane 1103-intel-size (B-139), Goggles 2 / Integra route: Intel Quick Sync refused for the size of a picture gets one more
delay test with its pictures held down; the same limits decide, and every ffmpeg of the run
gets exactly the arguments that passed. The run log says which pictures were large and late, and which encoder runs.

Fakes: the rig of tests/test_187_bridge_intel.py (the Pc of tests/test_bridge_186_x264.py). The numbers of the first test
are those of the report (Intel HD Graphics 620, 30 fps, 8 Mbps). No Intel card, no ffmpeg run, no goggles.
"""
import subprocess
import time
from pathlib import Path

import pytest
import test_187_bridge_intel as ti
import test_bridge_186_x264 as x186

bridge, UP, kinds, needs_upstream = x186.bridge, x186.UP, x186.kinds, x186.needs_upstream
NAME = ti.NAME

PROCESSOR = dict(p50=19.8, p95=41.5, largest=40_201, count=75, big=(0, 21.5, 40_201, True),
                 late=[(44, 60.2, 33_010, False), (45, 48.0, 33_001, False), (60, 43.3, 40_100, True)])
REPORTED = dict(p50=14.0, p95=134.3, largest=64_119, count=75, big=(0, 40.1, 64_119, True),
                late=[(31, 234.1, 30_111, False), (32, 200.9, 30_222, False), (30, 180.0, 47_000, True)])
HELD = dict(p50=13.0, p95=20.4, largest=47_300, count=75, big=(30, 18.8, 47_300, True),
            late=[(16, 25.5, 24_000, False), (17, 24.4, 24_100, False), (18, 23.3, 24_200, False)])
SIZE_ONLY, LATE_ONLY = dict(REPORTED, p95=20.0), dict(REPORTED, largest=47_000)


@pytest.fixture(autouse=True)
def fresh():
    bridge._INTEL_FELL_BACK.clear()
    yield
    bridge._INTEL_FELL_BACK.clear()


def held(args):
    return '-max_frame_size' in args


def encoder_part(cmd):
    """The encoder's arguments of one ffmpeg command: from -c:v to its last one."""
    i = cmd.index('-c:v')
    return cmd[i:cmd.index('-flush_packets', i) + 2]


def option(args, name):
    assert args.count(name) == 1, name
    return args[args.index(name) + 1]


def pc_with(monkeypatch, tmp_path, up=None, first=REPORTED, second=HELD, ms=20.0, processor_ms=20.0, processor=PROCESSOR,
            says=None):
    """The PC of the report: Intel graphics only; both encoders hold 30 pictures a second (ms = 20)."""
    pc = ti.pc_with(monkeypatch, tmp_path, up=up, ms=ms, processor_ms=processor_ms, says=says)
    pc.delays = []                        # the arguments of every delay test

    def measure(ffmpeg, args, fps, made, **kw):
        pc.delays.append((list(args), fps))
        return processor if 'libx264' in args else second if held(args) else first
    monkeypatch.setattr(bridge.bridge_intel, 'delay', measure)
    return pc


def not_used(pc):
    return [t for t in pc.logged if '%s is not used' % NAME in t]


# ---- the second try is accepted ----------------------------------------------------------------------------------

@kinds
@pytest.mark.parametrize('first', [REPORTED, SIZE_ONLY, dict(SIZE_ONLY, p50=19.8)],
                         ids=['size and worst delay', 'size', 'size, as fast as the processor'])
def test_held_pictures_pass_and_are_what_the_goggles_get(monkeypatch, tmp_path, up, first):
    pc = pc_with(monkeypatch, tmp_path, up=up, first=first).run(model='ZV900')
    assert [(option(a, '-c:v'), held(a), fps) for a, fps in pc.delays] == [
        ('libx264', False, 30), ('h264_qsv', False, 30), ('h264_qsv', True, 30)]
    normal, tested = pc.delays[1][0], pc.delays[2][0]
    assert option(normal, '-b:v') == option(normal, '-maxrate') == '8000000'
    assert (option(tested, '-b:v'), option(tested, '-maxrate'), option(tested, '-bufsize')) == ('6000000', '8000000', '384000')
    assert option(tested, '-max_frame_size') == '48000'
    assert encoder_part(pc.started[0]) == tested              # what ran is what was tested
    assert encoder_part(pc.intel[-1]) == tested and '-frames:v' in pc.intel[-1]        # its own command once, before the goggles
    assert bridge.INTEL_TEXT % (30, 6) in pc.said and pc.processor_lines() == [] and not_used(pc) == []
    assert any(' at 30 fps, 6 Mbps, ' in t and '+ qsv' in t for t in pc.said)


@kinds
def test_every_restart_and_every_new_start_keeps_the_tested_arguments(monkeypatch, tmp_path, up):
    pc = pc_with(monkeypatch, tmp_path, up=up)

    def again(engine):                    # goggles-bridge starts ffmpeg again: a capture restart, then a reconnect
        start, on = engine.kw['process_factory'], engine.kw['on_event']
        start(pc.up.engine.encoder_command(engine.settings), stdout=subprocess.PIPE)
        on(dict(event='session_ended'))
        on(dict(event='waiting', message='link lost'))
        start(pc.up.engine.encoder_command(engine.settings), stdout=subprocess.PIPE)
        on(dict(event='streaming'))
    pc.script = again
    pc.run(model='ZV900').run(model='ZV900')                  # and the next Start of the same program
    tested = pc.delays[2][0]
    assert held(tested) and len(pc.started) == 6
    assert [encoder_part(c) for c in pc.started] == [tested] * 6
    assert all(c == pc.started[0] for c in pc.started)


def test_held_pictures_that_fail_in_the_session_send_the_next_start_to_the_processor(monkeypatch, tmp_path):
    pc = pc_with(monkeypatch, tmp_path)

    def dies(engine):
        raise RuntimeError('Encoded frames repeatedly exceed the size limit. Lower the bitrate')
    pc.script = dies
    pc.fails(model='ZV900')
    pc.script = None
    pc.run(model='ZV900')
    assert [(option(c, '-c:v'), held(c)) for c in pc.started] == [('h264_qsv', True), ('libx264', False)]


# ---- the second try is refused: the same limits, and no third one -------------------------------------------------

REFUSED = {
    'still too large': dict(second=dict(HELD, largest=56_001)),
    'still late at its worst': dict(second=dict(HELD, p95=41.6)),
    'later as a rule': dict(second=dict(HELD, p50=19.9)),
    'not measured': dict(second=None),
}


@kinds
@pytest.mark.parametrize('case', REFUSED, ids=list(REFUSED))
def test_a_refused_second_try_leaves_the_processor(monkeypatch, tmp_path, up, case):
    pc = pc_with(monkeypatch, tmp_path, up=up, **REFUSED[case]).run(model='ZV900')
    assert [held(a) for a, _ in pc.delays] == [False, False, True]                      # one extra test, never two
    assert option(pc.started[0], '-c:v') == 'libx264' and len(not_used(pc)) == 1
    assert pc.processor_lines() == [bridge.X264_TEXT % (30, 8)]


def test_held_arguments_that_do_not_encode_this_screen_leave_the_processor(monkeypatch, tmp_path):
    pc = pc_with(monkeypatch, tmp_path)
    real = pc.prewarm

    def prewarm(cmd, **kw):
        if held(cmd):
            return subprocess.CompletedProcess(cmd, 1, '', '[h264_qsv @ 01] Error initializing the encoder\n')
        return real(cmd, **kw)
    pc.prewarm = prewarm
    pc.run(model='ZV900')
    assert option(pc.started[0], '-c:v') == 'libx264' and [held(a) for a, _ in pc.delays] == [False, False, True]
    assert len(not_used(pc)) == 1 and not_used(pc)[0].endswith('its test failed')


# ---- no second try -----------------------------------------------------------------------------------------------

NO_SECOND = {
    'too few pictures a second': dict(ms=22.0, processor_ms=8.0),
    'not measured': dict(first=None),
    'the processor not measured': dict(processor=None),
    'later than the processor as a rule': dict(first=dict(REPORTED, p50=19.9)),
    'only its worst delay': dict(first=LATE_ONLY),
    'the largest picture the goggles take': dict(first=dict(REPORTED, largest=56_000)),
}


@pytest.mark.parametrize('case', NO_SECOND, ids=list(NO_SECOND))
def test_what_smaller_pictures_cannot_mend_gets_no_second_try(monkeypatch, tmp_path, case):
    pc = pc_with(monkeypatch, tmp_path, **NO_SECOND[case]).run(model='ZV900')
    assert not any(held(a) for a, _ in pc.delays) and option(pc.started[0], '-c:v') == 'libx264' and len(not_used(pc)) == 1
    both = (dict(fps=30, delay=REPORTED), dict(fps=30, delay=PROCESSOR))
    assert bridge.bridge_intel.second_try(*both, bridge.MAX_FRAME_BYTES)                # the case itself is what stops it


@pytest.mark.parametrize('word, encoder', [('qsv', 'h264_qsv'), ('libx264', 'libx264')])
def test_an_encoder_chosen_by_hand_is_not_tested_twice(monkeypatch, tmp_path, word, encoder):
    pc = pc_with(monkeypatch, tmp_path)
    pc.argv = ()
    pc.run('--encoder=%s' % word, model='ZV900')
    assert pc.delays == [] and option(pc.started[0], '-c:v') == encoder and not held(pc.started[0])
    line = next(t for t in pc.logged if t.startswith('bridge path: device'))
    assert "encoder='%s'" % word in line                      # and the log names what runs


@pytest.mark.parametrize('stop_at, delays, pictures', [('first', 2, 1), ('second', 3, 1), ('picture', 3, 2)])
def test_stop_between_the_tries_ends_the_start(monkeypatch, tmp_path, stop_at, delays, pictures):
    pc = pc_with(monkeypatch, tmp_path)
    pressed, measure = [], bridge.bridge_intel.delay

    def delay(ffmpeg, args, fps, made, stopped, **kw):
        row = measure(ffmpeg, args, fps, made)
        if 'h264_qsv' in args and held(args) == (stop_at == 'second') and stop_at != 'picture':
            pressed.append(1)             # pressed when the pictures are already through: the test has its result
        return row

    def run(cmd, **kw):
        if held(cmd):
            pressed.append(1)
        return pc.prewarm(cmd, **kw)
    monkeypatch.setattr(bridge.bridge_intel, 'delay', delay)
    s = bridge.x264_settings(pc.up, {}, 'x.dll', 'ffmpeg.exe', 'ddagrab')
    object.__setattr__(s, 'x264_fps', 30)
    with pytest.raises(bridge.BridgeError) as e:
        bridge.intel_instead(pc.up, {}, 'x.dll', 'ffmpeg.exe', s, x186.INTEL, 'new', run, pc.logged.append,
                             tmp_path / 'bridge.jsonl', lambda: bool(pressed))
    assert str(e.value) == bridge.PREWARM_STOPPED_TEXT
    assert (len(pc.delays), len(pc.intel)) == (delays, pictures) and not_used(pc) == []


# ---- the arguments -----------------------------------------------------------------------------------------------

@pytest.mark.parametrize('fps', bridge.X264_RATES)
def test_the_held_arguments_at_every_rate(fps):
    for chosen in (m for m in bridge.BITRATE_CHOICES if m <= bridge.X264_MBPS):
        mbps = chosen * fps // 60
        args = bridge.intel_args(fps, mbps, held=True)
        average, peak = int(option(args, '-b:v')), int(option(args, '-maxrate'))
        size = int(option(args, '-max_frame_size'))
        assert average < peak == mbps * 1_000_000             # equal ones are CBR, where Intel ignores the size
        assert average / 8 / fps < size < bridge.MAX_FRAME_BYTES            # under an average picture it is ignored too
        assert int(option(args, '-bufsize')) <= bridge.MAX_VBV_BITS
        assert option(args, '-bf') == '0' and option(args, '-async_depth') == '1'


@needs_upstream
def test_a_command_without_the_tested_arguments_is_refused():
    s = bridge.intel_settings(UP, {}, 'x.dll', 'ffmpeg.exe', 'ddagrab')
    object.__setattr__(s, 'tested', tuple(bridge.intel_args(held=True)))
    object.__setattr__(s, 'held', True)
    assert encoder_part(bridge.check_settings(UP, s, 'new')) == list(s.tested)
    object.__setattr__(s, 'held', False)  # the mark is lost on the way to the command
    with pytest.raises(bridge.BridgeError, match='not the Intel arguments that were tested'):
        bridge.check_settings(UP, s, 'new')


@pytest.mark.parametrize('lost', ['held', 'tested'])
def test_a_mark_lost_after_the_second_test_never_starts_untested_arguments(monkeypatch, tmp_path, lost):
    pc = pc_with(monkeypatch, tmp_path)
    s = bridge.x264_settings(pc.up, {}, 'x.dll', 'ffmpeg.exe', 'ddagrab')
    object.__setattr__(s, 'x264_fps', 30)
    seen, real = [], bridge.prewarm_encoder

    def prewarm(up, settings, *a, **kw):
        out = real(up, settings, *a, **kw)
        if bridge.is_held(settings):      # after the last picture of the test, before the session
            seen.append(settings.tested)
            if lost == 'held':
                object.__setattr__(settings, 'held', False)
        return out
    monkeypatch.setattr(bridge, 'prewarm_encoder', prewarm)
    got = bridge.intel_instead(pc.up, {}, 'x.dll', 'ffmpeg.exe', s, x186.INTEL, 'new', pc.prewarm, pc.logged.append,
                               tmp_path / 'bridge.jsonl')
    assert seen == [tuple(pc.delays[2][0])]                   # what was measured last is what the command is held against
    if lost == 'held':
        assert got is None and 'not the Intel arguments that were tested' in not_used(pc)[0]
    else:
        assert got[0].tested == seen[0] and bridge.is_held(got[0])


# ---- the run log -------------------------------------------------------------------------------------------------

def test_the_log_names_the_large_and_the_late_pictures_of_every_test(monkeypatch, tmp_path):
    pc = pc_with(monkeypatch, tmp_path).run(model='ZV900')
    numbers = [t for t in pc.logged if 'pictures of that test' in t]
    assert len(numbers) == 2 and all('counted from 0 (the first 15 ' in t for t in numbers)
    intel, processor = numbers[0].split('; the processor ')
    assert intel.endswith('%s largest no. 0 (key) 40.1 ms 64119 bytes; latest no. 31 234.1 ms 30111 bytes, no. 32 200.9 ms '
                          '30222 bytes, no. 30 (key) 180.0 ms 47000 bytes' % NAME)
    assert processor == ('largest no. 0 (key) 21.5 ms 40201 bytes; latest no. 44 60.2 ms 33010 bytes, no. 45 48.0 ms 33001 '
                         'bytes, no. 60 (key) 43.3 ms 40100 bytes')
    assert numbers[1].endswith('%s largest no. 30 (key) 18.8 ms 47300 bytes; latest no. 16 25.5 ms 24000 bytes, no. 17 24.4 '
                               'ms 24100 bytes, no. 18 23.3 ms 24200 bytes' % NAME)
    why = [t for t in pc.logged if 'One more test' in t]
    assert len(why) == 1 and 'a picture of 64119 bytes, the goggles take 56000' in why[0]
    assert '30 fps, 6 Mbps on average and 8 at most, 48000 bytes' in why[0]
    assert [t for t in pc.logged if 'passed with its pictures held down' in t] == [bridge.INTEL_HELD_LOG % NAME]


def picture(kind, size):
    """One encoded picture of `size` bytes: an access unit delimiter, and for a key picture SPS and PPS, then its slice."""
    head = b'\x00\x00\x00\x01\x09\xf0' + (b'\x00\x00\x00\x01\x67sps\x00\x00\x00\x01\x68pps' if kind == 5 else b'')
    head += b'\x00\x00\x01' + bytes([0x60 | kind])
    return head + b'p' * (size - len(head))


def test_the_rows_of_the_delay_test():
    pictures = [picture(5, 900), picture(1, 80), picture(1, 90), picture(5, 700)]
    whole = b''.join(pictures)
    chunks = [(1.010, whole[:500]), (1.030, whole[500:940]), (1.050, whole[940:1060]), (1.900, whole[1060:])]
    assert bridge.bridge_intel.rows_of([1.0, 1.02, 1.04, 1.06], chunks) == [
        (0, 30.0, 900, True), (1, 30.0, 80, False), (2, 860.0, 90, False), (3, 840.0, 700, True)]
    assert not bridge.bridge_intel.is_key(b'') and not bridge.bridge_intel.is_key(b'\x00\x00\x01')


def test_the_delay_test_reports_its_largest_and_latest_pictures():
    class Encoder(ti.Encoder):
        def give(self):
            n = self.taken - 1
            if n == 3:
                time.sleep(0.2)           # the encoder's start: far the latest picture, and not one the delay counts
            self.out.put(picture(5 if n % 10 == 0 else 1, 500 if n == 20 else 100))
    row = bridge.bridge_intel.delay('ffmpeg', ['-c:v', 'x'], 100, [b'a', b'b'], count=30, popen=lambda cmd, **k: Encoder())
    assert row['big'][0] == 20 and row['big'][2:] == (500, True) and row['largest'] == 500
    late = [r[1] for r in row['late']]
    assert len(late) == 3 and late == sorted(late, reverse=True) and late[0] >= row['p95']
    assert all(r[0] >= bridge.bridge_intel.SKIP for r in row['late'])                   # the start of the encoder is not counted
    assert bridge.bridge_intel.picture_words(None) == 'not measured'


SETTINGS_LINE = {
    'the processor': (dict(second=dict(HELD, largest=60_000)), 'libx264', 30, 8),
    'Intel held': (dict(), 'qsv', 30, 6),
    'Intel': (dict(first=HELD), 'qsv', 30, 8),
}


@kinds
@pytest.mark.parametrize('case', SETTINGS_LINE, ids=list(SETTINGS_LINE))
def test_the_settings_line_names_the_encoder_that_runs(monkeypatch, tmp_path, up, case):
    kw, word, fps, mbps = SETTINGS_LINE[case]
    pc = pc_with(monkeypatch, tmp_path, up=up, **kw).run(model='ZV900')
    line = next(t for t in pc.logged if t.startswith('bridge path: device'))
    settings = line.split(', settings ', 1)[1]
    assert "encoder='%s'" % word in settings and 'amf' not in settings and 'encoder %s, settings' % word in line
    assert 'fps=%d,' % fps in settings.replace('capture_fps=', '') and 'bitrate_mbps=%d,' % mbps in settings


@needs_upstream
def test_the_settings_line_of_a_graphics_card_is_goggles_bridges_own_text():
    s = UP.engine.BridgeSettings(Path('x.dll'), Path('ffmpeg.exe'), fps=60, capture='ddagrab', encoder='amf')
    assert bridge.settings_words(s) == str(s) and "encoder='amf'" in str(s)
