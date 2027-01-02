"""1.10.4: goggles whose tinkerglass is newer than the one --tinkerglass speaks get one clear sentence.

tinkerglass' main (225afd69, not released on 31.12.2026) reports bcdDevice 0x0542, has two identical ff/54/01 interfaces
and answers a protocol 1 Hello with its own number, then hangs up. Up to 1.10.3 the mode said it was waiting for goggles
that were on USB the whole time. No device: made-up PnP nodes and PyUSB devices, and the fake control pipe.
"""
from types import SimpleNamespace

import pytest

import goggles_link as gl
import tg_usb
import tinkerglass_mode as tm
from fake_tg_bridge import FakeControlPipe
from test_tg_device_choice import A, _dev, _node

import shramko_goggles_link as sl

PREFIX = 'USB\\VID_2CA3&PID_0020'


def newer(tail='NEW', name='Goggles3-NEW', rev=0x0542):
    """Goggles on tinkerglass' main: the composite node and its two link interfaces (9 and 10), all with its bcdDevice."""
    parent = '%s\\%s' % (PREFIX, tail)
    return [_node(parent, name, rev=rev)] + [
        _node('%s&MI_%02X\\7&4444dddd&0&%04d' % (PREFIX, mi, mi), parent=parent, rev=rev, service='WinUSB') for mi in (9, 10)]


def _one_sentence(text):
    assert 'newer than the one this version knows (up to 0.4.0)' in text
    assert 'an update of this program is\n  coming' in text and "tinkerglass' own PC Display" in text
    assert text.count('. ') == 0 and text.endswith('.')               # one sentence
    assert '—' not in text and 'not supported' not in text


@pytest.fixture(autouse=True)
def _no_name(monkeypatch):
    monkeypatch.delenv('SHRAMKO_GOGGLES', raising=False)


@pytest.mark.parametrize('rev', [0x0541, 0x0542])
def test_goggles_with_the_newer_usb_mode_are_named_on_windows(rev):
    with pytest.raises(tg_usb.NewerTinkerglass) as e:
        tg_usb.choose('win32', nodes=newer(rev=rev))
    _one_sentence(str(e.value))


def test_goggles_with_the_newer_usb_mode_are_named_elsewhere():
    d = _dev(1, 4)
    d.bcdDevice = 0x0542
    with pytest.raises(tg_usb.NewerTinkerglass):
        tg_usb.choose('darwin', devices=[d])
    assert d.calls == []                                              # nothing was asked of them


def test_the_known_ones_beside_them_are_still_taken(monkeypatch):
    assert tg_usb.choose('win32', nodes=newer() + A).name == 'Goggles3-AAA'
    d = _dev(1, 4)
    d.bcdDevice = 0x0542
    assert tg_usb.choose('linux', devices=[d, _dev(2, 9)]).key == ('usb', 2, 9)
    monkeypatch.setenv('SHRAMKO_GOGGLES', 'Goggles3-NEW')             # --goggles names the newer one
    with pytest.raises(tg_usb.NewerTinkerglass):
        tg_usb.choose('win32', nodes=newer() + A)


def test_a_welcome_of_protocol_2_is_the_same_sentence_with_its_version():
    pipe = FakeControlPipe(protocol=2)
    with pytest.raises(tg_usb.NewerTinkerglass) as e:
        gl.ControlClient(opener=lambda: pipe).launch('pcdisplay', ['-1'])
    assert '(0.9.0-test)' in str(e.value) and pipe.closed
    assert [r[0] for r in pipe.requests] == ['hello']                 # no Launch went out


def _launcher(monkeypatch):
    monkeypatch.setattr(sl, 'say', lambda text='', mark=True: None)
    monkeypatch.setattr(sl, 'log_only', lambda text='', mark=True: None)
    monkeypatch.setattr(sl, 'set_phase', lambda phase: None)
    monkeypatch.setattr(sl, 'remember_device', lambda name: None)
    monkeypatch.setattr(tm, 'present', lambda log=None: True)


def test_the_program_stops_with_the_sentence_and_does_not_wait_for_goggles(monkeypatch):
    _launcher(monkeypatch)
    monkeypatch.setattr(sl.time, 'sleep', lambda s: pytest.fail('it waits for goggles that are on USB'))
    monkeypatch.setattr(tm, 'choose', lambda: tg_usb.choose('win32', nodes=newer()))
    with pytest.raises(sl.Fatal) as e:
        sl.tinkerglass_rounds([], SimpleNamespace(), SimpleNamespace(run=lambda *a, **k: pytest.fail('streamed')))
    _one_sentence(str(e.value))


def test_the_answer_of_protocol_2_ends_the_session_with_the_sentence_alone(monkeypatch):
    """The whole way: the sender opens the link, the goggles answer protocol 2, the launcher stops without a retry."""
    import eyepiece_pc
    _launcher(monkeypatch)
    pipe = FakeControlPipe(protocol=2)
    monkeypatch.setattr(tm, 'choose', lambda: tg_usb.TgDevice('USB\\X', 'Goggles3-NEW'))
    monkeypatch.setattr(tg_usb, 'open_interface', lambda proto, device=None: pipe)
    asked = []

    def run(args, log=None):
        asked.append(1)
        try:
            gl.open_tinkerglass(log=lambda *a: None)
        except gl.TinkerglassError as e:
            raise (eyepiece_pc.ReceiverRefused if e.permanent else eyepiece_pc.GogglesLost)(str(e)) from e
    pc = SimpleNamespace(run=run, ReceiverRefused=eyepiece_pc.ReceiverRefused, GogglesLost=eyepiece_pc.GogglesLost,
                         PictureStopped=eyepiece_pc.PictureStopped, StreamError=eyepiece_pc.StreamError)
    with pytest.raises(sl.Fatal) as e:
        sl.tinkerglass_rounds([], SimpleNamespace(), pc)
    assert asked == [1] and 'web app' not in str(e.value)             # nothing to fix there, and no second try
    assert '(0.9.0-test) is newer than the one this version knows' in str(e.value)
