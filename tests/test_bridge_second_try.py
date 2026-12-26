"""1.6.7 (lane fix-a F4): the Goggles 2 / Integra path has a second way to grab the screen, and names the right card.

Reports A-20261207-0002 and -0004 (hybrid laptops), A-20261209-0018 (AMD only): ddagrab itself failed ("Generic error
in an external library"), four tries differing in fps and bitrate failed the same way in a second, and the AMD PC was
told to check its NVIDIA driver. Fakes only: no goggles, no USB, no ffmpeg."""
import types

import pytest
import test_bridge_161_f1c as f1c
from test_bridge_163_f4_no_nvidia_amd import LEFT_OVER, NONE, pc  # noqa: F401 - `pc` is the fixture

bridge = f1c.bridge

GRAB = ('[fc#0 @ 000001] Task finished with error: Generic error in an external library\n'
        '[fc#0 @ 000001] Terminating thread with error: Generic error in an external library\n'
        '[vost#0:0/h264_nvenc @ 000002] [enc:h264_nvenc @ 000003] Could not open encoder before EOF\n')
RADEON = [('AMD Radeon RX 7600', 'amd')]
BOTH = [('NVIDIA GeForce GTX 1060', 'nvidia'), ('AMD Radeon(TM) Graphics', 'amd')]


REAL_SETTINGS = f1c.fake_settings


def settings(dll, ffmpeg, **kw):
    s = REAL_SETTINGS(dll, ffmpeg, **kw)
    s.capture = kw.get('capture') or 'ddagrab'
    return s


REAL_CMD_OF = f1c.cmd_of


def cmd_of(s, frames=0):
    cmd = REAL_CMD_OF(s, frames)
    if s.capture == 'gfxcapture':
        cmd[cmd.index('-i') + 1] = cmd[cmd.index('-i') + 1].replace('ddagrab=', 'gfxcapture=')
    return [c.replace('h264_nvenc', 'h264_amf') if s.encoder == 'amf' else c for c in cmd]


def choose(tmp_path, passes, stderr=GRAB, opts=None, other=None):
    """choose_settings with test encodes that pass where `passes(cmd text)`; (settings, row, tries, said)."""
    tries, said = [], []

    def run(cmd, **kw):
        text = ' '.join(cmd)
        tries.append(('gfxcapture' if 'gfxcapture=' in text else 'ddagrab',
                      'x264' if 'libx264' in text else 'amf' if 'h264_amf' in text else 'nvenc', f1c.fps_of(cmd),
                      f1c.mbps_of(cmd)))
        ok = passes(text)
        if ok == 'timeout':
            raise f1c.subprocess.TimeoutExpired(cmd, kw['timeout'], stderr=stderr)
        return f1c.subprocess.CompletedProcess(cmd, 0 if ok else 1, '', '' if ok else stderr)

    def check(s, run):
        f1c.cmd_of = cmd_of
        try:
            return f1c.fake_check_encoder(s, run=run)
        finally:
            f1c.cmd_of = REAL_CMD_OF
    up = types.SimpleNamespace(engine=types.SimpleNamespace(check_encoder=check, BridgeSettings=settings,
                                                            encoder_command=cmd_of))
    kw = {} if other is None else dict(other_encoder=lambda enc: other)
    got = []
    try:
        got = bridge.choose_settings(up, opts or {}, 'x.dll', 'ffmpeg.exe', 'new', said.append, lambda t: None,
                                     tmp_path / 'run.jsonl', run=run, **kw)
    except bridge.BridgeError as e:
        return None, str(e), tries, said
    return got[0], got[1], tries, said


def cards(tries):
    """The tests on a graphics card: lane 186 adds the processor's after all of them (tests/test_bridge_186_x264.py)."""
    out = [t for t in tries if t[1] != 'x264']
    assert out == tries[:len(out)]
    return out


def test_a_screen_ddagrab_cannot_grab_is_grabbed_another_way(tmp_path):
    s, row, tries, said = choose(tmp_path, lambda text: 'gfxcapture=' in text)
    assert s is not None, row
    assert (s.capture, s.fps, s.bitrate_mbps) == ('gfxcapture', 100, 32)        # the same numbers
    assert tries == [('ddagrab', 'nvenc', 100, 32)] * 2 + [('gfxcapture', 'nvenc', 100, 32)]
    assert row['result'] == 'fallback' and any('another one (gfxcapture)' in t for t in said)


@pytest.mark.parametrize('argv, advice', [((), False), (('--capture=gfxcapture',), True)])
def test_a_still_screen_never_sends_back_to_the_capture_that_failed(tmp_path, monkeypatch, argv, advice):
    class Rc(dict):                                        # ddagrab fails twice, then everything passes
        n = 0

        def get(self, key, default=0):
            self.n += 1
            return 1 if self.n <= 2 and not argv else 0

    def script(engine, r):
        assert engine.settings.capture == 'gfxcapture'
        for _ in range(3):
            engine.kw['on_event'](dict(event='capture_restart'))
    for name, what in (('cmd_of', cmd_of), ('fake_settings', settings), ('STDERR', GRAB)):
        monkeypatch.setattr(f1c, name, what)
    r = f1c.run(tmp_path, monkeypatch, rc=Rc(x=1), argv=argv, script=script)
    said = [t for t in r.said if t.startswith('The screen is still')]
    assert len(said) == 1 and ('--capture=ddagrab' in said[0]) == advice, r.said


def test_gfxcapture_is_never_first_and_only_once(tmp_path):
    s, _, tries, _ = choose(tmp_path, lambda text: True)
    assert s.capture == 'ddagrab' and tries == [('ddagrab', 'nvenc', 100, 32)]
    s, text, tries, _ = choose(tmp_path, lambda text: False)
    assert s is None and [t[0] for t in cards(tries)] == ['ddagrab', 'ddagrab', 'gfxcapture', 'ddagrab', 'ddagrab']
    assert 'with gfxcapture' in text and 'Nothing but the identity request was sent to the goggles' in text
    assert '--capture=ddagrab' not in text                    # never the advice to go back to what just failed


@pytest.mark.parametrize('passes, stderr, opts', [
    (lambda text: False, f1c.STDERR, None),                                # NVENC itself refused: no other grab
    (lambda text: 'timeout', GRAB, None),                                  # slow is not "cannot grab"
    (lambda text: False, GRAB, {'capture': 'ddagrab'}),                    # the person's own choice
    (lambda text: False, '', None)],                                       # ffmpeg said nothing
    ids=['nvenc', 'slow', 'chosen', 'silent'])
def test_no_other_grab_when_the_grab_is_not_the_reason(tmp_path, passes, stderr, opts):
    s, _, tries, _ = choose(tmp_path, passes, stderr, opts)
    assert s is None and {t[0] for t in cards(tries)} == {'ddagrab'} and len(cards(tries)) == 4


def test_the_other_cards_encoder_comes_last(tmp_path):
    s, row, tries, said = choose(tmp_path, lambda text: 'h264_amf' in text, stderr=f1c.STDERR, other='amf')
    assert s is not None, row
    assert s.encoder == 'amf' and [t[1] for t in tries] == ['nvenc'] * 4 + ['amf']
    assert any('NVIDIA NVENC encoder did not work' in t and 'AMD AMF' in t for t in said)
    # chosen by hand: not replaced
    s, _, tries, _ = choose(tmp_path, lambda text: 'h264_amf' in text, f1c.STDERR, {'encoder': 'nvenc'}, 'amf')
    assert s is None and {t[1] for t in tries} == {'nvenc'}


@pytest.mark.parametrize('enc, cards, dlls, want', [
    ('nvenc', BOTH, {'nvenc': True, 'amf': True}, 'amf'), ('amf', BOTH, {'nvenc': True, 'amf': True}, 'nvenc'),
    ('nvenc', BOTH, LEFT_OVER, None), ('amf', RADEON, {'nvenc': True, 'amf': True}, None)])
def test_the_other_encoder_needs_its_card_and_its_driver(enc, cards, dlls, want):
    assert bridge.second_encoder(enc, cards, dlls) == want


@pytest.mark.parametrize('dlls', [NONE, LEFT_OVER])
def test_an_amd_pc_without_its_driver_is_not_told_about_nvidia(tmp_path, monkeypatch, pc, dlls):  # noqa: F811
    pc(RADEON, dlls)
    with pytest.raises(bridge.BridgeError) as e:
        f1c.run(tmp_path, monkeypatch, rc={(100, 32): 1, (60, 24): 1, (60, 16): 1})
    assert 'NVIDIA' not in str(e.value) and 'AMD driver' in str(e.value) and 'AMD Radeon RX 7600' in str(e.value)
    assert 'Nothing but the identity request was sent to the goggles' in str(e.value)


@pytest.mark.parametrize('cards, dlls, tried', [
    (BOTH, NONE, True), (RADEON, {'nvenc': False, 'amf': True}, True), (RADEON, LEFT_OVER, False),
    (RADEON + [('?', 'unknown')], NONE, True)])
def test_the_amd_text_only_when_it_is_sure(cards, dlls, tried):
    assert bridge.card_problem(cards, dlls, tried=tried) is None
