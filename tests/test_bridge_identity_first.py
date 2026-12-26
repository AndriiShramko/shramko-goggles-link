"""1.6.7 F3, step 1: on the Goggles 2 / Integra path the one identity request goes out before the encoder test.

Fakes only: the goggles of scripts/simulate_goggles2.py on the DUML level, a fake engine, fake PnP lists, the PC's video
cards and the encoder test replaced. No USB device, no PnP query, no ffmpeg.

- an Integra that Windows calls e3t: one identity request, then everything as before (the encoder test, the card's text);
- what follows the encoder test is as before: a silent device gets all PROBE_ATTEMPTS requests there;
- another model is refused before the encoder test, two DJI devices and a busy claim before anything is written.
"""
import errno
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / 'orchestrator', ROOT / 'scripts', ROOT / 'tests'):
    sys.path.insert(0, str(p))

import bridge_goggles2 as bridge  # noqa: E402
import simulate_goggles2 as sim  # noqa: E402
import test_bridge_161_f1 as f1  # noqa: E402

ONE = {bridge.IDENTITY: 1}
E3T = 'e3t-987654321ABCDEF'
INTEL = [('Intel Arc B580', 'intel')]
NVIDIA = [('NVIDIA GeForce RTX 4090', 'nvidia')]


class Rig:
    """run_bridge with one fake device; `order` is what happened: 'open', 'encoder test', 'engine'."""

    def __init__(self, monkeypatch, tmp_path):
        self.mp, self.dir, self.order, self.said, self.logged = monkeypatch, tmp_path, [], [], []
        self.tests_pass, self.cards, self.dlls = True, NVIDIA, dict(nvenc=True, amf=False)
        self.dev = sim.pnp_device(None, 'not_zv902', bus_name=E3T)
        self.pnp, self.run_engine, self.opened = None, lambda factory: None, []
        monkeypatch.setattr(bridge, 'PROBE_READ_MS', 1)
        monkeypatch.setattr(bridge, 'PROBE_WINDOW_S', 0.05)
        monkeypatch.setattr(bridge, 'video_cards', lambda *a, **k: list(self.cards))
        monkeypatch.setattr(bridge, 'encoder_dlls', lambda *a, **k: dict(self.dlls))
        monkeypatch.setattr(bridge, 'choose_settings', self.choose)

    def choose(self, up, opts, dll, ffmpeg, *a, **k):
        self.order.append('encoder test')
        if not self.tests_pass:
            raise bridge.BridgeError('The video encoder (x) could not encode on this PC')
        return bridge.make_settings(up, opts, dll, ffmpeg), {}

    def open(self, dll=None):
        self.order.append('open')
        self.opened.append(self.goggles.open())
        return self.opened[-1]

    def run(self, identity='E3T ZV901 AC SIM', argv=(), real=False, **goggles):
        def engine(e):
            self.order.append('engine')
            self.run_engine(e.kw['transport_factory'])
        up = f1.fake_up(engine, [])
        self.goggles = sim.FakeGoggles(up, identity=identity, **goggles)
        kw = dict(transport=self.open, identity_first=True, hardware_check=True)
        if real:                          # the caller's defaults: no simulated transport, as the launcher calls it
            kw = dict(dll='x.dll', ffmpeg='ffmpeg.exe')
            self.mp.setattr(bridge, 'driver_problem', lambda *a, **k: None)
            self.mp.setattr(bridge, 'control_opener', lambda *a, **k: self.open)
            self.mp.setattr(bridge, 'upstream_commit', lambda *a: 'x')
        return bridge.run_bridge(self.dev, [f1.FLAG] + list(argv), self.said.append, self.logged.append,
                                 log_dir=self.dir, up=up, pnp=self.pnp or (lambda: [self.dev]),
                                 prewarm_run=lambda *a, **k: None, process_factory=lambda *a, **k: None,
                                 console_close=lambda on_close: (lambda: None), **kw)


@pytest.fixture
def rig(monkeypatch, tmp_path):
    return Rig(monkeypatch, tmp_path)


@pytest.mark.parametrize('real', [False, True], ids=['simulated', 'as the launcher calls it'])
@pytest.mark.parametrize('identity', ['E3T ZV901 AC SIM', 'E3T ZV900 AC SIM'])
def test_a_pc_without_nvidia_or_amd_still_learns_which_goggles_it_has(rig, identity, real):
    rig.cards, rig.dlls, rig.tests_pass = INTEL, dict(nvenc=False, amf=False), False      # lane 186: nor the processor
    with pytest.raises(bridge.BridgeError) as e:
        rig.run(identity, real=real)
    assert rig.goggles.got == ONE and rig.order == ['open', 'encoder test'] and rig.opened[0].closed
    assert 'no NVIDIA or AMD video card' in str(e.value)              # the same ending as before
    assert 'Nothing was sent' not in str(e.value) and 'the identity request' in str(e.value)
    assert any(identity in t for t in rig.logged) and rig.said == []  # in the run log, nothing new in the window


def test_the_identity_request_comes_before_a_failing_encoder_test(rig):
    rig.tests_pass = False
    with pytest.raises(bridge.BridgeError, match='could not encode'):
        rig.run()
    assert rig.order == ['open', 'encoder test'] and rig.goggles.got == ONE and rig.opened[0].closed


def test_an_integra_named_e3t_goes_on_as_before(rig):
    got = []

    def engine(factory):
        t = factory('x.dll')
        got.append(t.stage)
        t.write(bridge.build_packet('heartbeat', 2))
    rig.run_engine = engine
    rig.run()
    assert rig.order == ['open', 'encoder test', 'engine', 'open'] and got == [2]
    assert rig.goggles.got == {bridge.IDENTITY: 2, bridge.HEARTBEAT: 1}


def test_goggles_2_without_the_risk_box_are_asked_for_it_as_before(rig):
    rig.run_engine = lambda factory: factory('x.dll')
    with pytest.raises(bridge.ConsentRefused):
        rig.run('E3T ZV900 AC SIM')
    assert set(rig.goggles.got) == {bridge.IDENTITY} and rig.order[:2] == ['open', 'encoder test']


def test_a_silent_device_gets_the_three_tries_after_the_encoder_test_as_before(rig):
    def engine(factory):
        retry = f1_retry(rig)
        while True:
            try:
                return factory('x.dll')
            except retry:
                pass
    rig.run_engine = engine
    with pytest.raises(bridge.IdentityRefused, match=r'did not answer the identity request \(3 tries\)'):
        rig.run(cold_identity=False)
    assert rig.goggles.got == {bridge.IDENTITY: 1 + bridge.PROBE_ATTEMPTS}
    assert rig.order == ['open', 'encoder test', 'engine'] + ['open'] * 3 and all(k.closed for k in rig.opened)


def test_an_integra_that_is_still_starting_up_keeps_its_three_tries(rig):
    """Review of F3: silent before the encoder test and to the first two tries after it, then it answers. On
    origin/main it streams; the request before the encoder test must not use up one of the three tries."""
    got = []

    def engine(factory):
        for n in range(bridge.PROBE_ATTEMPTS):
            rig.goggles.cold_identity = n == bridge.PROBE_ATTEMPTS - 1
            try:
                got.append(factory('x.dll').stage)
            except f1_retry(rig):
                pass
    rig.run_engine = engine
    rig.run(cold_identity=False)
    assert got == [2] and rig.goggles.got == {bridge.IDENTITY: 1 + bridge.PROBE_ATTEMPTS}


def f1_retry(rig):
    return rig.goggles.up.usb.UsbTransportError


@pytest.mark.parametrize('identity', ['E3T ZV300 SIM', 'E3T ZV9011', 'e3t zv901', 'WM170 ZV901', ''])
def test_another_model_is_refused_before_the_encoder_test(rig, identity):
    with pytest.raises(bridge.IdentityRefused):
        rig.run(identity)
    assert rig.goggles.got == ONE and rig.order == ['open'] and rig.opened[0].closed


def test_no_device_any_more_is_no_request_and_no_failed_try(rig):
    rig.pnp = lambda: []
    rig.run()
    assert rig.goggles.got == {} and rig.order == ['encoder test', 'engine']


def test_two_dji_devices_get_nothing(rig):
    rig.pnp = lambda: [rig.dev, dict(rig.dev, bus_name='Goggles3-B', port='Port_#0009')]
    with pytest.raises(bridge.DeviceRefused, match='More than one DJI device'):
        rig.run()
    assert rig.goggles.got == {} and rig.order == []


def test_a_busy_link_stops_before_anything_is_written(rig):
    def busy(dll):
        raise bridge.BusyClaim(bridge.BUSY_TEXT)
    rig.open = busy
    with pytest.raises(bridge.BusyClaim):
        rig.run()
    assert rig.goggles.got == {} and rig.order == []


def test_a_link_that_does_not_open_yet_is_left_to_the_engine(rig):
    def closed(dll):
        raise OSError(errno.ENODEV, 'not there yet')
    rig.open = closed
    rig.run()
    assert rig.goggles.got == {} and rig.order == ['encoder test', 'engine']
    assert any('not opened' in t for t in rig.logged)


def test_a_link_that_does_not_close_is_left_to_the_engine(rig):
    """Review of F3: unplugged between the answer and the close: the run goes on as if nothing had been asked."""
    first = rig.open

    def broken(dll):
        link = first(dll)

        def close():
            raise OSError(errno.ENODEV, 'gone')
        link.close = close
        return link
    rig.open = broken
    rig.run()
    assert rig.goggles.got == ONE and rig.order == ['open', 'encoder test', 'engine']


def test_the_probe_flag_asks_once_and_never_tests_the_encoder(rig):
    rig.run(argv=[bridge.PROBE_FLAG])
    assert rig.goggles.got == ONE and rig.order == ['open']
