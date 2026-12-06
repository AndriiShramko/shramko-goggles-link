"""TG_PIPE_TCP (a PC Display bridge on TCP, for host tests) names a bridge on this PC only: 127.0.0.1:<port>.

Any other host, or no valid port, is refused with one line before anything is sent: in the sender (a permanent
TinkerglassError) and in the launcher (one Fatal at the start of tinkerglass_rounds). No device, no socket.
"""
from types import SimpleNamespace

import pytest

import goggles_link as gl
import tg_usb

import shramko_goggles_link as sl  # noqa: E402


@pytest.mark.parametrize('value, want', [('127.0.0.1:5555', ('127.0.0.1', 5555)), (':5555', ('127.0.0.1', 5555)),
                                         ('5555', ('127.0.0.1', 5555)), ('', None)])
def test_a_bridge_on_this_pc_is_taken(monkeypatch, value, want):
    monkeypatch.setenv('TG_PIPE_TCP', value)
    assert tg_usb.tcp_override() == want


@pytest.mark.parametrize('value', ['192.168.1.20:5555', 'example.com:5555', 'localhost:5555', '0.0.0.0:5555',
                                   '[::1]:5555', '127.0.0.1:0', '127.0.0.1:70000', '127.0.0.1:port'])
def test_anything_else_is_refused(monkeypatch, value):
    monkeypatch.setenv('TG_PIPE_TCP', value)
    with pytest.raises(tg_usb.TcpRefused) as e:
        tg_usb.tcp_override()
    assert '127.0.0.1:<port>' in str(e.value) and 'Nothing was sent' in str(e.value)


def test_the_sender_refuses_for_good_and_opens_no_socket(monkeypatch):
    opened = []
    monkeypatch.setattr(tg_usb, 'TcpPipe', lambda *a: opened.append(a))
    monkeypatch.setattr(gl, 'control', lambda: pytest.fail('no control link either'))
    monkeypatch.setenv('TG_PIPE_TCP', '10.0.0.7:5555')
    with pytest.raises(gl.TinkerglassError) as e:
        gl.open_tinkerglass(log=lambda *a: None)
    assert e.value.permanent and opened == [] and '10.0.0.7' in str(e.value)


def test_the_launcher_refuses_at_its_start(monkeypatch):
    runs = []
    monkeypatch.setattr(sl, 'say', lambda text='', mark=True: None)
    monkeypatch.setattr(sl, 'log_only', lambda text='', mark=True: None)
    monkeypatch.setenv('TG_PIPE_TCP', 'example.com:5555')
    with pytest.raises(sl.Fatal) as e:
        sl.tinkerglass_rounds([], SimpleNamespace(), SimpleNamespace(run=lambda *a, **k: runs.append(a)))
    assert runs == [] and 'TG_PIPE_TCP=example.com:5555 is not used' in str(e.value)
