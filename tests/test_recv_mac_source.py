"""lane 181-recv: on macOS (no RNDIS driver, #263) the receive source opens the goggles' RNDIS link over libusb
(gui/recv/usbnet.open_usb_udp_socket) when no OS adapter has a 192.168.60.x address, connects it like the UDP socket,
and state.net follows it. The opener is faked: a socket-like object over a real UDP socket to a fake goggles on
127.0.0.1. No USB, no goggles."""
import socket

import pytest

from gui.recv import api as api_mod
from gui.recv import session as session_mod
from gui.recv.session import ReceiveSession
from gui.recv.source import LOCAL_PORT, UdpLiveSource
from test_recv_session import FakeGoggles, make_clip, wait_for

NOWHERE = '192.0.2.1'       # TEST-NET: no OS adapter of this PC is on its /24, like 192.168.60.2 on a Mac


class FakeUsbSocket:
    """What open_usb_udp_socket returns, as far as the source uses it; the goggles are really at `port` on 127.0.0.1."""

    def __init__(self, port):
        self.port = port
        self.connected = self.timeout = None
        self.closed = False
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.bind(('127.0.0.1', 0))

    def connect(self, address):
        self.connected = address
        self._sock.connect(('127.0.0.1', self.port))

    def settimeout(self, value):
        self.timeout = value
        self._sock.settimeout(value)

    def send(self, data):
        return self._sock.send(data)

    def recv(self, size):
        return self._sock.recv(size)

    def close(self):
        self.closed = True
        self._sock.close()


class Opener:
    def __init__(self, port=None, error=None):
        self.port, self.error = port, error
        self.calls, self.made = [], []

    def __call__(self, local_port):
        self.calls.append(local_port)
        if self.error:
            raise OSError(self.error)
        self.made.append(FakeUsbSocket(self.port))
        return self.made[-1]


@pytest.fixture(scope='module')
def clip(tmp_path_factory):
    return make_clip(tmp_path_factory.mktemp('clip'), seconds=2)


@pytest.fixture
def cleanup():
    made = []
    yield made
    for thing in made:
        thing.close() if isinstance(thing, FakeGoggles) else thing.stop(wait=20)
    assert not session_mod.receiving()


def test_on_macos_without_an_address_the_usb_link_carries_the_stream(clip, cleanup, tmp_path):
    fake = FakeGoggles(clip)
    cleanup.append(fake)
    opener = Opener(fake.port)
    source = UdpLiveSource(host=NOWHERE, port=9003, platform='darwin', usb_opener=opener)
    rx = ReceiveSession(source, folder=tmp_path)
    cleanup.append(rx)
    rx.start()
    assert wait_for(lambda: rx.snapshot()['phase'] == 'live')
    usb = opener.made[0]
    assert opener.calls == [LOCAL_PORT] and usb.connected == (NOWHERE, 9003) and usb.timeout == 0.25
    assert source.via == 'usb' and source.net == 'ready' and fake.sessions == 1
    assert rx.snapshot()['stats']['width'] == 640
    rx.stop(wait=20)
    assert usb.closed


def test_on_macos_a_failed_usb_init_is_no_adapter_and_is_tried_again(cleanup, tmp_path):
    opener = Opener(error='the goggles are not on USB (VID 2CA3, PID 0020)')
    source = UdpLiveSource(host=NOWHERE, port=9003, platform='darwin', usb_opener=opener)
    api = api_mod.ReceiveApi(None, None, tg_present=lambda: False, make_source=lambda: source, ffmpeg=lambda: None, folder=tmp_path,
                             platform='darwin', net_status=lambda: pytest.fail('netsetup is a Windows path'),
                             session_options={'link_poll_s': 0.1})
    assert api.state()['net'] == 'no_adapter'
    assert api.start({'consent': True})['ok']
    cleanup.append(api._rx)
    assert wait_for(lambda: len(opener.calls) >= 3)
    state = api.state()
    assert state['phase'] == 'waiting_link' and state['net'] == 'no_adapter'
    assert state['message'] == 'shell.rx_msg_no_adapter' and source.net == 'no_adapter'


def test_on_macos_state_net_is_ready_once_the_rndis_init_succeeded(cleanup, tmp_path):
    quiet = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)     # goggles that do not answer yet
    quiet.bind(('127.0.0.1', 0))
    try:
        opener = Opener(quiet.getsockname()[1])
        api = api_mod.ReceiveApi(None, None, tg_present=lambda: False, ffmpeg=lambda: None, folder=tmp_path, platform='darwin',
                                 make_source=lambda: UdpLiveSource(host=NOWHERE, port=9003, platform='darwin',
                                                                   usb_opener=opener),
                                 net_status=lambda: pytest.fail('netsetup is a Windows path'))
        assert api.start({'consent': True})['ok']
        cleanup.append(api._rx)
        assert wait_for(lambda: api.state()['phase'] == 'waiting_picture')
        state = api.state()
        assert state['net'] == 'ready' and state['message'] == 'shell.rx_msg_waiting_picture'
        assert len(opener.calls) == 1
    finally:
        quiet.close()


def test_off_macos_the_usb_link_is_never_opened(cleanup, tmp_path):
    opener = Opener(error='must not be called')
    source = UdpLiveSource(host=NOWHERE, port=9003, platform='win32', usb_opener=opener)
    rx = ReceiveSession(source, folder=tmp_path, link_poll_s=0.1)
    cleanup.append(rx)
    rx.start()
    assert wait_for(lambda: rx.snapshot()['phase'] == 'waiting_link')
    wait_for(lambda: False, 0.4)
    assert opener.calls == [] and source.net is None
