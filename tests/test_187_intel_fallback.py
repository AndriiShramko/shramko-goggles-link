"""Lane 187-small (finding 1): a PC where Intel (Quick Sync) passes every test but then fails in the session must fall
back to the processor at the next Start, exactly as 1.8.6 streamed with the processor on such a PC; and --encoder=libx264
forces the processor by hand.

The rig of tests/test_187_bridge_intel.py (the Pc of tests/test_bridge_186_x264.py). No Intel card, no ffmpeg run, no
goggles.
"""
import pytest
import test_187_bridge_intel as ti
import test_bridge_186_x264 as x186

bridge, UP = x186.bridge, x186.UP


def enc(cmd):
    return cmd[cmd.index('-c:v') + 1]


@pytest.fixture(autouse=True)
def fresh():
    """Each test starts like a fresh program launch and leaves nothing for the others."""
    fell = getattr(bridge, '_INTEL_FELL_BACK', None)     # getattr: the negative control runs on the old code
    if fell is not None:
        fell.clear()
    yield
    if fell is not None:
        fell.clear()


def test_a_late_intel_failure_sends_the_next_start_to_the_processor(monkeypatch, tmp_path):
    pc = ti.pc_with(monkeypatch, tmp_path, up=UP)
    pc.run(model='ZV901')
    assert enc(pc.started[0]) == 'h264_qsv'              # Intel first: it passed every test on this PC

    def dies(engine):
        raise RuntimeError('Encoded frames repeatedly exceed the size limit. Lower the bitrate')
    pc.script = dies
    with pytest.raises(bridge.BridgeError):
        pc.run(model='ZV901')                            # it fails in the session: the run ends with an error
    pc.script, pc.started = None, []
    pc.run(model='ZV901')
    assert enc(pc.started[0]) == 'libx264', 'the next Start took the failing Intel encoder again: %s' % enc(pc.started[0])


def test_a_fresh_launch_tries_intel_again(monkeypatch, tmp_path):
    # the fall-back lasts the program's life, keyed by the run's log directory: a different directory tries Intel again
    bridge.note_intel_fell_back(tmp_path / 'an-earlier-run')
    pc = ti.pc_with(monkeypatch, tmp_path, up=UP)
    pc.run(model='ZV901')
    assert enc(pc.started[0]) == 'h264_qsv'


@pytest.mark.parametrize('word', ['libx264', 'x264'])
def test_encoder_libx264_forces_the_processor(monkeypatch, tmp_path, word):
    # Intel would be quicker here, but the person named the processor by hand: no comparison, no Intel test
    pc = ti.pc_with(monkeypatch, tmp_path, up=UP, delay=ti.QUICK)
    pc.argv = ()
    pc.run('--encoder=%s' % word, model='ZV901')
    assert enc(pc.started[0]) == 'libx264' and pc.intel == [] and pc.measured == []


def test_encoder_libx264_is_accepted_without_a_graphics_card_encoder(monkeypatch, tmp_path):
    # an Intel-only PC (no NVENC, no AMF DLL): --encoder=libx264 is not refused, the processor streams
    pc = ti.pc_with(monkeypatch, tmp_path, cards=ti.INTEL, dlls=ti.NO_DLL, up=UP)
    pc.argv = ()
    pc.run('--encoder=libx264', model='ZV901')
    assert enc(pc.started[0]) == 'libx264'
