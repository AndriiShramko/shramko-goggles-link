"""G8 of candidate 1.8.1 (59c28050), the lead's decisions F1, F2a and F2b on the Goggles -> PC tab.

F1: for the whole of Start's service-mode step the page shows an enabled Stop (state: phase preparing, step
service_mode); Stop and the window close reach the launcher's reach loop itself (REACH_DEADLINE 'cancel'), which ends at
its next check, before the next round and before the service-mode command; after a failed step the OTG path may start,
but only with the reason shown, never after Stop.
F2a: the reason in the status line (state's message rx_msg_fallback during the network step, `fallback` while that path
runs), and the window process writes this tab's own run log (gui/recv/runlog.py) like the console's.
F2b: the OTG source's UDP socket is a client socket (connect, no bind): a bind of 192.168.60.1:12346 made Windows
Firewall ask on the first Start (measured 19.12 on a PC without a rule: bind then connect, a prompt in 3 s; connect
only, none).
Every fix has its NEG next to it. Fakes only: no goggles, no USB, no adb, no network step, no firewall."""
import os
import socket
import sys
import threading
import types
from pathlib import Path

import pytest

import shramko_goggles_link as sl
from gui.recv import api as api_mod
from gui.recv import runlog
from gui.recv import source as source_mod
import test_recv_reach_cancel_consent as cancel_consent
from test_recv_reach_cancel_consent import BEGIN_STEPS, Rig
from test_reconnect_clock_180 import Usb, install

ROOT = Path(__file__).resolve().parents[1]
make = cancel_consent.make          # the fixture: a ReceiveApi on the Rig's fakes


def _settle(api):
    api._reach_thread.join(10)
    assert not api._reach_thread.is_alive()


# ---- F1: an enabled Stop all through the step, and Stop reaches the reach loop --------------------------------------

def test_the_whole_service_mode_step_is_a_running_phase_with_stop(make):
    rig = Rig()
    api = make(rig)
    api.start({'consent': True})
    assert rig.in_reach.wait(5)
    s = api.state()
    # RX_RUN of shell.html holds preparing: the button is Stop, enabled (not stopping); can_start stays False
    assert s['phase'] == 'preparing' and s['step'] == 'service_mode' and s['message'] == 'shell.rx_msg_service_mode', s
    assert s['can_start'] is False and s['fallback'] == ''
    html = (ROOT / 'gui' / 'ui' / 'shell.html').read_text(encoding='utf-8')
    assert "const RX_RUN = ['preparing'," in html
    rig.end_reach.set()
    _settle(api)
    assert api.state()['step'] == ''                     # NEG: a session runs now, no step


def test_neg_no_step_no_step_flag(make):
    api = make(Rig())
    s = api.state()
    assert s['phase'] == 'idle' and s['step'] == '' and s['fallback'] == '', s


@pytest.mark.parametrize('how', ['stop', '_close'])
def test_stop_tells_the_reach_and_shows_stopping_until_the_step_ended(make, how):
    rig = Rig(reach_ok=False)
    api = make(rig)
    api.start({'consent': True})
    assert rig.in_reach.wait(5)
    assert rig.cancel is api._cancel and not rig.cancel.is_set()
    getattr(api, how)()
    assert rig.cancel.is_set()
    s = api.state()
    assert s['phase'] == 'stopping' and s['message'] == 'shell.rx_msg_service_stopping' and s['can_start'] is False, s
    rig.end_reach.set()                                  # the failed step's end: no OTG path after Stop
    _settle(api)
    assert not BEGIN_STEPS & set(rig.calls) and api._rx is None, rig.calls
    s = api.state()
    assert s['phase'] == 'idle' and s['can_start'] is True and s['fallback'] == '' and s['message'] == 'shell.rx_msg_idle'


def _alone(monkeypatch, detect_hook=None):
    """The real reach_service_mode on a fake clock and fake USB (test_reconnect_clock_180.install): the goggles
    answer in stock mode; after the first service-mode command adb finds them."""
    clock = [1000.0]
    monkeypatch.setattr(sl, 'time', types.SimpleNamespace(monotonic=lambda: clock[0],
                                                           sleep=lambda s: clock.__setitem__(0, clock[0] + s)))
    monkeypatch.setattr(sl, 'say', lambda text='', mark=True: None)
    monkeypatch.setattr(sl, 'log_only', lambda text, mark=True: None)
    state = ['home']
    usb = Usb(lambda: state[0])
    install(monkeypatch, usb)
    G = sys.modules['goggles_usb'].Goggles
    real_detect, real_enable = G.detect, G.enable

    def detect(self):
        if detect_hook:
            detect_hook()
        return real_detect(self)

    def enable(self, log=None):
        ok = real_enable(self, log)
        state[0] = 'service'
        return ok
    monkeypatch.setattr(G, 'detect', detect)
    monkeypatch.setattr(G, 'enable', enable)
    return usb


def test_stop_during_detect_sends_no_service_mode_command(monkeypatch):
    cancel = threading.Event()
    usb = _alone(monkeypatch, detect_hook=cancel.set)    # Stop lands while the goggles are asked who they are
    with pytest.raises(sl.ServiceModeCancelled):
        sl.reach_within(usb, 1, {'close_assistant': False}, 90.0, total_s=90.0, cancel=cancel)
    assert usb.sends == []
    assert sl.REACH_DEADLINE == {'at': None, 's': None, 'until': None, 'cancel': None, 'silent': None}


def test_neg_without_stop_the_same_reach_sends_the_command_and_ends_in_service_mode(monkeypatch):
    cancel = threading.Event()
    usb = _alone(monkeypatch)
    sl.reach_within(usb, 1, {'close_assistant': False}, 90.0, total_s=90.0, cancel=cancel)
    assert len(usb.sends) == 1 and sl.REACH_DEADLINE['cancel'] is None


def test_stop_before_a_round_ends_the_reach_at_its_top(monkeypatch):
    monkeypatch.setattr(sl, 'assistant_gate', lambda *a: pytest.fail('a round began after Stop'))
    ev = threading.Event()
    ev.set()
    monkeypatch.setitem(sl.REACH_DEADLINE, 'cancel', ev)
    with pytest.raises(sl.ServiceModeCancelled):
        sl.reach_service_mode(object(), close_assistant=False)


def test_neg_no_cancel_set_is_a_no_op_and_other_callers_never_see_one():
    sl.reach_total()
    assert sl.REACH_DEADLINE['cancel'] is None
    assert issubclass(sl.ServiceModeCancelled, sl.Fatal) and not issubclass(sl.ServiceModeCancelled,
                                                                           sl.ServiceModeTimeout)


def test_the_real_reach_service_passes_the_cancel_and_captures_its_lines():
    text = Path(api_mod.__file__).read_text(encoding='utf-8')     # conftest fakes api_mod.reach_service itself
    body = text[text.index('def reach_service('):text.index('def saved_folder(')]
    assert 'def reach_service(bus, total_s, cancel=None' in body and 'cancel=cancel' in body
    assert 'with runlog.capture(sl):' in body


# ---- F2a: the reason in the window --------------------------------------------------------------------------------

def test_a_failed_step_shows_why_before_and_while_the_otg_path_runs(make):
    rig = Rig(reach_ok=False)
    in_step, end_step = threading.Event(), threading.Event()

    def slow_setup():
        rig.calls.append('net_setup')
        in_step.set()
        assert end_step.wait(10)
        return {'result': 'ok'}
    api = make(rig, net_setup=slow_setup)
    rig.end_reach.set()
    api.start({'consent': True})
    assert in_step.wait(5)
    s = api.state()                                     # the network step of the OTG path: the reason shows first
    assert s['phase'] == 'preparing' and s['message'] == 'shell.rx_msg_fallback' and s['vars'] == {'why': 'no adb'}, s
    end_step.set()
    _settle(api)
    assert api._rx is not None and api._rx.source.name == 'udp'
    s = api.state()
    assert s['fallback'] == 'no adb' and s['step'] == '', s
    api.stop()
    api._rx.stop(wait=5)
    assert api.state()['fallback'] == ''                 # ended: no reason left over


def test_neg_service_mode_reached_shows_no_fallback(make):
    rig = Rig()
    rig.end_reach.set()
    api = make(rig)
    api.start({'consent': True})
    _settle(api)
    assert api._rx.source.name == 'adb' and api.state()['fallback'] == ''


def test_service_mode_not_tried_shows_why_too(make):
    rig = Rig()
    why = 'DJI Assistant 2 is open (this program never closes it)'
    api = make(rig, net_status=lambda: 'ready')
    api._normal_goggles = lambda: {'bus': '', 'why': why}
    assert api.start({'consent': True})['ok']
    assert api._rx.source.name == 'udp' and api.state()['fallback'] == why


def test_neg_the_old_start_without_goggles_in_normal_mode_shows_no_fallback(make):
    rig = Rig()
    api = make(rig, net_status=lambda: 'ready')
    api._normal_goggles = lambda: None
    assert api.start({'consent': True})['ok']
    assert api._rx.source.name == 'udp' and api.state()['fallback'] == ''


def test_a_new_start_forgets_the_last_reason(make):
    rig = Rig()
    api = make(rig, net_status=lambda: 'ready')
    api._normal_goggles = lambda: {'bus': '', 'why': 'two or more DJI Goggles 3 are on USB'}
    api.start({'consent': True})
    api.stop()
    api._rx.stop(wait=5)
    api._normal_goggles = lambda: None
    api.start({'consent': True})
    assert api._fallback is None and api.state()['fallback'] == ''


def test_the_two_new_texts_are_backend_messages_with_their_placeholder():
    assert {'shell.rx_msg_fallback', 'shell.rx_msg_service_stopping'} <= set(api_mod.MESSAGES)
    for lang in (ROOT / 'gui' / 'ui' / 'i18n').glob('*.json'):
        text = lang.read_text(encoding='utf-8')
        assert '"shell.rx_msg_service_stopping"' in text and '{why}' in text, lang.name


# ---- F2a: the window's run log -------------------------------------------------------------------------------------

def _logs():
    return Path(os.environ['LOCALAPPDATA']) / 'ShramkoGogglesLink' / 'logs'


def test_a_start_of_the_tab_writes_its_own_run_log_like_the_console(make):
    rig = Rig(reach_ok=False)
    rig.end_reach.set()
    api = make(rig, net_status=lambda: 'ready')
    api._log = None                                      # the program's run log, not the test's list
    api.start({'consent': True, 'record': False})
    _settle(api)
    files = sorted(_logs().glob('run-*-recv.log'))
    assert len(files) == 1 and sl.LOG['path'] == files[0] == runlog.current()   # Report a problem reads this one
    text = files[0].read_text(encoding='utf-8')
    assert sl.program_text() in text and 'Goggles -> PC tab' in text and 'Start, source live, record False' in text
    assert 'service mode was not reached (no adb); the USB network path is used' in text, text
    api.stop()
    assert 'Goggles -> PC: Stop pressed' in files[0].read_text(encoding='utf-8')


def test_neg_while_a_pc_session_log_is_open_the_line_goes_there(tmp_path, monkeypatch):
    fh = open(tmp_path / 'session.log', 'w', encoding='utf-8')
    try:
        monkeypatch.setitem(sl.LOG, 'fh', fh)
        runlog.line('Goggles -> PC: x')
        fh.flush()
    finally:
        fh.close()
    assert 'Goggles -> PC: x' in (tmp_path / 'session.log').read_text(encoding='utf-8')
    assert not _logs().exists() or not list(_logs().glob('run-*-recv.log'))


def test_capture_sends_say_and_log_only_to_the_tab_log_and_puts_everything_back():
    path = runlog.begin('test')
    out, err = sys.stdout, sys.stderr
    with runlog.capture(sl):
        sl.say('The goggles are connected but not answering yet (they may still be starting up). Waiting...')
        sl.log_only('USB link: libusb0; interfaces: 3 ff/43/01')
    assert sys.stdout is out and sys.stderr is err and sl.LOG['fh'] is None and sl.LOG['path'] == path
    text = path.read_text(encoding='utf-8')
    assert 'not answering yet' in text and 'USB link: libusb0' in text, text


def test_neg_capture_leaves_an_open_session_log_alone(tmp_path, monkeypatch):
    fh = open(tmp_path / 'session.log', 'w', encoding='utf-8')
    monkeypatch.setitem(sl.LOG, 'fh', fh)
    out = sys.stdout
    try:
        with runlog.capture(sl):
            assert sys.stdout is out and sl.LOG['fh'] is fh
    finally:
        fh.close()
    assert runlog.current() is None


def test_the_tab_logs_keep_start_logs_rotation():
    base = _logs()
    base.mkdir(parents=True)
    for i in range(25):
        (base / ('run-20261201-0000%02d.log' % i)).write_text('x', encoding='utf-8')
    path = runlog.begin('rotation')
    left = sorted(base.glob('run-*.log'))
    assert len(left) == 20 and path in left and (base / 'run-20261201-000024.log') in left


# ---- F2b: no listening socket of our choosing on the goggles' network ---------------------------------------------

class _Goggles:
    """A UDP peer on 127.0.0.1 that answers every datagram to the address and port it came from."""

    def __init__(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(('127.0.0.1', 0))
        self.sock.settimeout(5)
        self.port = self.sock.getsockname()[1]
        self.seen = []
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self):
        try:
            data, peer = self.sock.recvfrom(2048)
            self.seen.append(peer)
            self.sock.sendto(b'answer:' + data, peer)
        except OSError:
            pass


def test_the_otg_socket_is_a_client_socket_and_still_hears_the_goggles(monkeypatch):
    binds = []
    real = socket.socket

    class Spy(real):
        def bind(self, address):
            binds.append(address)
            return super().bind(address)
    peer = _Goggles()
    monkeypatch.setattr(source_mod.socket, 'socket', Spy)
    sock = source_mod.open_socket('127.0.0.1', '127.0.0.1', peer.port)       # as UdpLiveSource.open() calls it
    monkeypatch.setattr(source_mod.socket, 'socket', real)
    try:
        assert binds == []                               # no bind(): Windows picks the address and a free port
        assert sock.getsockname()[0] == '127.0.0.1' and sock.getpeername() == ('127.0.0.1', peer.port)
        sock.send(b'hello')
        sock.settimeout(5)
        assert sock.recv(2048) == b'answer:hello'        # the goggles answer the port the request came from
        assert peer.seen == [sock.getsockname()]
    finally:
        sock.close()
        peer.sock.close()


def test_neg_a_route_through_another_address_is_refused_and_closed(monkeypatch):
    made = []
    real = socket.socket

    class Spy(real):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            made.append(self)
    monkeypatch.setattr(source_mod.socket, 'socket', Spy)
    with pytest.raises(OSError, match='not the goggles network'):
        source_mod.open_socket('192.168.60.1', '127.0.0.1', 9)
    assert made and made[0].fileno() == -1               # closed, nothing left open


def test_the_otg_source_still_opens_through_open_socket(monkeypatch):
    seen = []
    monkeypatch.setattr(source_mod, 'link_address', lambda host, port: '192.168.60.1')
    monkeypatch.setattr(source_mod, 'open_socket', lambda *a: seen.append(a) or types.SimpleNamespace(close=lambda: 0))
    src = source_mod.UdpLiveSource(platform='win32')
    src.open()
    assert seen == [('192.168.60.1', source_mod.GOGGLES_HOST, source_mod.GOGGLES_PORT)]      # no local port: no bind
    assert src.via == 'udp'
