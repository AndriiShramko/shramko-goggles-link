"""1.6.7 F3: a Goggles 3 that Windows calls e3t goes from the Goggles 2 / Integra path to the Goggles 3 path.

The launcher's own bridge_path() and reach_service_mode() run here over a fake Windows device list and a fake device
that counts every packet (scripts/simulate_goggles2.py). No USB, no adb, no ffmpeg, no goggles.

Device-safety rule 3: service mode only for a device that answered ZV902 twice. So in every case below that is not
"ZV902 twice", the device has got identity requests (00/ff) and nothing else, and no driver was set up.
"""
import functools
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / 'orchestrator', ROOT / 'eyepiece-pc', ROOT / 'scripts', ROOT / 'tests'):
    sys.path.insert(0, str(p))

import bridge_goggles2 as bridge  # noqa: E402
import deploy_goggles3 as deploy  # noqa: E402
import device_profiles as dp  # noqa: E402
import goggles_usb  # noqa: E402
import shramko_goggles_link as sl  # noqa: E402
import simulate_goggles2 as sim  # noqa: E402
import test_bridge_161_f1 as f1  # noqa: E402
import winpnp  # noqa: E402

try:
    import hand_over
except ImportError:                       # the negative control: the old code has no such module
    hand_over = types.SimpleNamespace(active=lambda: False, forget=lambda: None, accept=lambda d: False, VERDICT='x',
                                      is_this=lambda d, n: False, same_name_and_port=lambda d: False)

FLAG = '--experimental-bridge'
G3, INTEGRA, G2, N3 = 'E3T ZV902 AC SIM', 'E3T ZV901 AC SIM', 'E3T ZV900 AC SIM', 'E3T ZV300 AC SIM'
ASK = (0x00, 0xFF)
E3T, PORT, INST = 'e3t-987654321ABCDEF', 'Port_#0004.Hub_#0002', 'USB\\VID_2CA3&PID_0020\\987654321ABCDEF'
OTHER_INST = 'USB\\VID_2CA3&PID_0020\\5&1F10FE4B&0&1'
REAL_REACH = sl.reach_service_mode


class Done(Exception):
    """The scene is over: where the real code would wait on, or send the Goggles 3 handshake."""


def pnp_nodes(bus=E3T, port=PORT, inst=INST, driver='libusb0_device', tags=('rndis', 'storage')):
    """The Windows nodes of one DJI device; `tags` () = the plain Goggles 3 layout (only MI_03..07)."""
    def node(mi, service, cls='libusb-win32 devices', name=''):
        return dict(id='USB\\VID_2CA3&PID_0020&MI_%02d\\8&%s&0&%04d' % (mi, abs(hash(inst)) % 9999, mi), mi=mi,
                    service=service, cls=cls, name=name or 'MI%02d' % mi, bus_name='', parent=inst, location='',
                    problem=0 if service else 28)
    out = [dict(id=inst, mi=None, service='usbccgp', cls='USB', name='USB Composite Device', bus_name=bus, problem=0,
                parent='USB\\ROOT_HUB30\\X', location=port)]
    if 'rndis' in tags:
        out.append(node(0, 'usb_rndis', 'Net', 'Remote NDIS Compatible Device'))
    if 'storage' in tags:
        out.append(node(2, 'USBSTOR', 'USB', 'USB Mass Storage Device'))
    return out + [node(mi, driver) for mi in (3, 4, 5, 6, 7)]


def entry(**kw):
    """One winpnp.dji_devices() entry of that device."""
    return winpnp.dji_devices(pnp_nodes(**kw))[0]


class Device(sim.FakeGoggles):
    """Answers the identity request with `answers` in turn (the last one again and again); None = silent."""

    def __init__(self, *answers):
        self.answers, self.links = list(answers), []
        super().__init__(types.SimpleNamespace(usb=types.SimpleNamespace(UsbTransportError=RuntimeError)))

    identity = property(lambda self: self.answers.pop(0) if len(self.answers) > 1 else self.answers[0],
                        lambda self, value: None)
    cold_identity = property(lambda self: self.answers[0] is not None, lambda self, value: None)

    def open(self):
        self.links.append(super().open())
        return self.links[-1]

    def got_kinds(self):
        return [(w[9], w[10]) for link in self.links for w in link.writes]


class Usb3Link:
    """The same device as goggles_usb opens it."""
    label, iface, ep_out, ep_in, bus_proven = 'simulated iface 4', 4, 0x04, 0x85, True

    def __init__(self, device):
        self.device = device

    def open(self):
        self.k = self.device.open()

    def close(self):
        self.k.close()

    def write(self, data, timeout_ms=500):
        self.k.write(data)

    def read(self, length=65536, timeout_ms=0):
        return self.k.read(timeout_ms=1)


class Rig:
    def __init__(self, mp, tmp_path):
        self.mp, self.said, self.logged, self.setups, self.handshakes = mp, [], [], [], []
        self.device, self.nodes, self.adb_rounds, self.rounds, self.order = None, pnp_nodes(), [], 12, []
        self.usb0_calls, self.on_hand_over, self.clock = [], lambda: None, 0.0
        dll = tmp_path / 'libusb0_device.dll'
        dll.write_text('x')
        hand_over.forget()
        for k in ('SHRAMKO_GOGGLES', 'SHRAMKO_BRIDGE_ENC', 'SHRAMKO_BRIDGE_F1', 'SHRAMKO_DEV_ENABLE_SCAN'):
            mp.delenv(k, raising=False)
        mp.setitem(winpnp.SELECT, 'bus_name', None)
        mp.setitem(winpnp.SELECT, 'port', None)
        mp.setattr(bridge, 'PROBE_READ_MS', 1)
        mp.setattr(bridge, 'PROBE_WINDOW_S', 0.05)
        # the PC: an Intel card only, no encoder of NVIDIA or AMD (the people of r-problems F3)
        mp.setattr(bridge, 'video_cards', lambda *a, **k: [('Intel Arc B580', 'intel')])
        mp.setattr(bridge, 'encoder_dlls', lambda *a, **k: dict(nvenc=False, amf=False))
        mp.setattr(bridge, 'choose_settings', lambda up, opts, d, ff, *a, **k: (
            self.order.append('encoder test'), (bridge.make_settings(up, opts, d, ff), {}))[1])
        mp.setattr(bridge, 'control_opener', lambda *a, **k: lambda d: self.device.open())
        mp.setattr(bridge, 'install_console_close', lambda *a: (lambda: None))
        mp.setattr(bridge, 'upstream_commit', lambda *a: 'x')
        self.engine = lambda factory: None

        def run(e):
            self.order.append('engine')
            self.engine(e.kw['transport_factory'])
        mp.setattr(bridge, 'run_bridge', functools.partial(bridge.run_bridge, up=f1.fake_up(run, []), dll=str(dll)))
        # Windows
        mp.setattr(winpnp, 'usb_nodes', lambda present=True: list(self.nodes))
        mp.setattr(winpnp, 'dji_assistant_processes', lambda: [])
        mp.setattr(goggles_usb.sys, 'platform', 'win32')
        mp.setattr(goggles_usb, '_system32', lambda name: 'C:\\SIM\\' + name)
        mp.setattr(goggles_usb, 'libusb0_dlls', lambda: [])

        def usb0(dll_, wanted, bus_name='', strict=False):
            self.usb0_calls.append((bus_name, strict))
            return [Usb3Link(self.device)], ['4 ff/43/01'], False, 1, 'simulated'
        mp.setattr(goggles_usb, '_libusb0_links', usb0)

        def handshake(g, link, plan):
            self.handshakes.append(link.model_code)
            raise Done()
        mp.setattr(goggles_usb.Goggles, '_handshake', handshake)
        # the launcher
        import eyepiece_pc
        import tinkerglass_guard
        mp.setattr(eyepiece_pc, 'find_ffmpeg', lambda *a, **k: 'C:/ff/ffmpeg.exe')
        mp.setattr(tinkerglass_guard, 'present', lambda *a, **k: False)
        mp.setattr(sl, 'say', self.say)
        mp.setattr(sl, 'log_only', self.logged.append)
        mp.setattr(sl, 'environment_report', lambda: '')
        mp.setattr(sl, 'remember_device', lambda name: None)
        mp.setattr(sl, 'setup_winusb', lambda *a: self.setups.append(a) or True)
        mp.setitem(sl.LOG, 'path', tmp_path / 'run.log')

    def say(self, text=''):
        self.said.append(text)
        if text == getattr(sl, 'HAND_OVER_TEXT', None):
            self.on_hand_over()

    def bridge(self, *argv):
        return sl.bridge_path([FLAG, *argv])

    def goggles3(self, bridge_run=False):
        """The Goggles 3 path after it, for at most `rounds` rounds. `bridge_run` as main() passes it (review 3 M1)."""
        def find():
            self.adb_rounds.append(1)
            if len(self.adb_rounds) > self.rounds:
                raise Done()

        def sleep(s):
            self.clock += s
        with self.mp.context() as m:
            m.setattr(sl.time, 'sleep', sleep)
            m.setattr(sl.time, 'monotonic', lambda: self.clock)
            REAL_REACH(types.SimpleNamespace(find_goggles=find, kill_server=lambda: None, seen=None),
                       bridge_run=bridge_run)

    def both(self):
        """bridge_path(), then the Goggles 3 path if the launcher goes on to it. 'handshake' when the device would now
        get the Goggles 3 handshake, 'waits' when the launcher only waits, else the text it stopped with."""
        try:
            if self.bridge():
                return 'bridge'
            self.goggles3(bridge_run=True)       # main() runs bridge_path() only when bridge_run_of(argv) is True
        except Done:
            return 'handshake' if self.handshakes else 'waits'
        except sl.Fatal as e:
            return str(e)


@pytest.fixture
def rig(monkeypatch, tmp_path):
    yield Rig(monkeypatch, tmp_path)
    hand_over.forget()


def only_asked(rig, times=None):
    got = rig.device.got_kinds()
    return set(got) <= {ASK} and not rig.handshakes and not rig.setups and (times is None or len(got) == times)


# ---- the Goggles 3 that Windows calls e3t -----------------------------------------------------------------

def test_goggles3_named_e3t_reach_the_goggles3_path(rig):
    rig.device = Device(G3)
    assert rig.both() == 'handshake'
    assert rig.device.got_kinds() == [ASK, ASK] and rig.handshakes == ['zv902']       # asked twice, then not before
    assert rig.order == [] and rig.setups == []                                       # no encoder test, no driver
    assert sl.HAND_OVER_TEXT in rig.said and 'service mode' in sl.HAND_OVER_TEXT
    assert rig.usb0_calls == [(E3T, False)]


def test_the_handed_over_device_is_opened_as_unknown(rig):
    rig.device = Device(G3)
    assert rig.bridge() is False and hand_over.active()
    g = goggles_usb.Goggles.open()
    assert [link.model_code for link in g.links] == [None]


def test_a_late_answer_is_handed_over_too(rig):
    """Silent to the first request, ZV902 to the next one (the goggles were starting up)."""
    rig.device = Device(None, G3)
    rig.mp.setattr(bridge, 'encoder_dlls', lambda *a, **k: dict(nvenc=True, amf=False))

    def engine(factory):
        rig.device.answers.pop(0)
        factory('x.dll')
    rig.engine = engine
    assert rig.both() == 'handshake'
    assert rig.device.got_kinds() == [ASK] * 3 and rig.order == ['encoder test', 'engine']


@pytest.mark.parametrize('how', ['Ctrl+C', 'window closed', 'window closed, engine raises'])
def test_a_stop_while_the_answer_arrives_is_a_stop(rig, how):
    """Review of F3: ZV902 comes in the moment the person stops the run. No hand-over: nothing turns service mode on
    after "Stopped. Nothing more is sent to the goggles."."""
    rig.device, close = Device(None, G3), []
    rig.mp.setattr(bridge, 'encoder_dlls', lambda *a, **k: dict(nvenc=True, amf=False))
    rig.mp.setattr(bridge, 'install_console_close', lambda on_close, *a: close.append(on_close) or (lambda: None))
    rig.mp.setattr(bridge, 'CLOSE_WAIT_S', 0)

    def engine(factory):
        rig.device.answers.pop(0)
        try:
            factory('x.dll')
        except bridge.Refused:
            if how == 'Ctrl+C':
                raise KeyboardInterrupt from None
            close[0]('CTRL_CLOSE_EVENT')
            if how.endswith('raises'):
                raise
    rig.engine = engine
    assert 'answered the identity request as "E3T ZV902' in rig.both()
    assert not hand_over.active() and only_asked(rig, 2) and rig.adb_rounds == []


# ---- everything else is as before -------------------------------------------------------------------------

@pytest.mark.parametrize('name', [E3T, 'e3t', ''])
@pytest.mark.parametrize('answer', [INTEGRA, G2, N3, None, 'E3T ZV9021', 'e3t zv902', 'WM170 ZV902', 'E3T ZV902 ZV901',
                                    'E3T ZV901 ZV902', 'E3T  ZV902'])
def test_any_other_answer_never_leaves_the_bridge_path(rig, name, answer):
    rig.device, rig.nodes = Device(answer), pnp_nodes(bus=name)

    def nothing_encodes(*a, **k):                  # lane 186: neither the card nor the processor
        raise bridge.BridgeError('no encoder')
    rig.mp.setattr(bridge, 'choose_settings', nothing_encodes)
    out = rig.both()
    assert not hand_over.active() and only_asked(rig, 1) and rig.adb_rounds == []
    refused = answer not in (INTEGRA, G2, None, 'E3T ZV901 ZV902')   # the last starts as an Integra's: as before
    assert ('answered the identity request as' if refused else 'no NVIDIA or AMD video card') in out


def test_an_integra_named_e3t_streams_as_before(rig):
    rig.device = Device(INTEGRA)
    rig.mp.setattr(bridge, 'encoder_dlls', lambda *a, **k: dict(nvenc=True, amf=False))
    stages = []
    rig.engine = lambda factory: stages.append(factory('x.dll').stage)
    assert rig.both() == 'bridge'
    assert rig.order == ['encoder test', 'engine'] and stages == [2] and only_asked(rig, 2)
    assert rig.said[0] == sl.BRIDGE_START_TEXT and len(rig.said) == 2     # that and the plan line: nothing new said


def test_a_goggles3_that_replaces_a_streaming_integra_is_refused_as_before(rig):
    rig.device = Device(INTEGRA, INTEGRA, G3)
    rig.mp.setattr(bridge, 'encoder_dlls', lambda *a, **k: dict(nvenc=True, amf=False))

    def engine(factory):
        factory('x.dll')                  # the Integra: it streams
        factory('x.dll')                  # the same port later: ZV902
    rig.engine = engine
    assert 'answered the identity request as' in rig.both()
    assert not hand_over.active() and only_asked(rig, 3)


@pytest.mark.parametrize('bus', ['GogglesIntegra-1', 'Goggles2-1'])
def test_a_name_that_says_another_model_is_never_handed_over(rig, bus):
    rig.device, rig.nodes = Device(G3), pnp_nodes(bus=bus)
    assert 'answered the identity request as' in rig.both()
    assert not hand_over.active() and only_asked(rig, 1)


def test_a_handed_over_e3t_the_program_cannot_open_never_asks_to_install(rig):
    # One-button law: WinUSB is now a supported driver, so the Integra / Goggles 2 path no longer tells the
    # person to install DJI Assistant 2. For the ambiguous e3t device (no model in its USB name) no driver is
    # ever set up here; when it cannot be opened the message asks for no install, no Zadig, no administrator.
    rig.device, rig.nodes = Device(G3), pnp_nodes(driver='WinUSB')
    out = rig.both()
    for banned in ('install', 'zadig', 'assistant', 'administrator', 'DJI driver 5.0.0.7'):
        assert banned.lower() not in (out or '').lower(), banned
    assert rig.device.got_kinds() == [] and rig.setups == [] and not hand_over.active()


def test_the_probe_flag_never_hands_over(rig):
    rig.device = Device(G3)
    assert rig.bridge(bridge.PROBE_FLAG) is True
    assert not hand_over.active() and only_asked(rig, 1)


def test_without_the_flag_e3t_is_refused_with_nothing_sent(rig):
    # 1.7.1: with a driver bound the one e3t is asked first (tests/test_e3t_goggles3.py); without one, nothing is sent
    rig.nodes = pnp_nodes(driver='')
    rig.device = Device(G3)
    with pytest.raises(sl.Fatal, match='Nothing was sent to them'):
        rig.goggles3()
    assert rig.device.got_kinds() == []


# ---- between the two requests -----------------------------------------------------------------------------

@pytest.mark.parametrize('second', [INTEGRA, G2, N3])
def test_the_answer_changes_to_another_model(rig, second):
    """ZV902, then ZV901: e.g. an Integra with the same serial on the same port."""
    rig.device = Device(G3, second)
    out = rig.both()
    if second == N3:
        assert 'It has a start of its own (below), so this program left it as it is' in out and 'no service mode' in out
    else:       # review 3 M2 (lead): the bridge refusal of lane first-screen, the run carries the flag
        assert 'This program did not use service mode on it and changed nothing on the device' in out
        assert 'unplug them, plug them in' in out and 'Start Goggles 2 / Integra' not in out
        assert 'not supported' not in out
    assert only_asked(rig, 2)


@pytest.mark.parametrize('second', ['E3T', 'E3T ZV902 ZV901', 'E3T ZV9021', 'WM170 ZV902', 'e3t zv902', 'E3T ZV902B'])
def test_a_second_answer_that_says_nothing_is_never_goggles3(rig, second):
    rig.device = Device(G3, second)
    assert rig.both() == 'waits' and only_asked(rig)


def test_a_text_that_is_no_answer_to_our_request_is_never_goggles3(rig):
    """Review of F3: "E3T ZV902" in bytes that are not the reply to this request (no frame, another sequence)."""
    rig.device = Device(G3)
    rig.on_hand_over = lambda: rig.mp.setattr(Usb3Link, 'read', lambda *a, **k: b'E3T ZV902 AC')
    rig.mp.setattr(goggles_usb.Goggles, '_drain', lambda g, link: None)
    assert rig.both() == 'waits' and only_asked(rig)


def real_enable(rig):
    """detect() and enable() run on: [what was sent, after which answers of that open] until service mode."""
    sent = []

    def handshake(g, link, plan):
        sent.append(('handshake', len(rig.device.links)))
        return b'<dji id="e3t_zv902" formal="01.00.0000">' + plan['expect']

    def service_mode(g, link, plan, log):
        sent.append(('service mode', len(rig.device.links)))
        raise Done()
    rig.mp.setattr(goggles_usb.Goggles, '_handshake', handshake)
    rig.mp.setattr(goggles_usb.Goggles, '_run_enable', service_mode)
    return sent


def test_service_mode_comes_after_an_answer_of_that_very_open(rig):
    rig.device = Device(G3)
    sent = real_enable(rig)
    rig.both()
    assert sent == [('handshake', 2), ('handshake', 3), ('service mode', 3)]
    assert [[(w[9], w[10]) for w in link.writes] for link in rig.device.links] == [[ASK]] * 3


@pytest.mark.parametrize('tags', [('rndis', 'storage'), ()], ids=['whole', 'half-built list: verdict unknown'])
@pytest.mark.parametrize('now', [INTEGRA, G2, N3, 'E3T'])
def test_another_device_between_the_two_opens_of_the_goggles3_path(rig, now, tags):
    """Review of F3: detect() closes the link and enable() opens it again (a WinUSB path is the same for an Integra with the
    same instance id). The device there now gets its own question, never the handshake or service mode."""
    rig.device = Device(G3, G3, now)
    rig.on_hand_over = lambda: setattr(rig, 'nodes', pnp_nodes(tags=tags))
    sent = real_enable(rig)
    with pytest.raises(RuntimeError, match='did not answer on USB'):
        rig.bridge()
        rig.goggles3()
    assert sent == [('handshake', 2)] and set(rig.device.got_kinds()) == {ASK} and rig.setups == []


def test_silent_to_the_second_request(rig):
    rig.device = Device(G3)
    rig.on_hand_over = lambda: rig.device.answers.__setitem__(0, None)
    assert rig.both() == 'waits' and only_asked(rig) and any('not answering yet' in t for t in rig.said)


def test_the_device_disappears_between_the_requests(rig):
    rig.device = Device(G3)
    rig.on_hand_over = lambda: setattr(rig, 'nodes', [])
    assert rig.both() == 'waits' and only_asked(rig, 1)


@pytest.mark.parametrize('back', [dict(port='Port_#0009.Hub_#0002'), dict(inst=OTHER_INST), dict(bus='e3t-OTHER')])
def test_another_device_comes_back_instead(rig, back):
    """Another port, instance id or name is not the device that answered: nothing more is sent."""
    rig.device = Device(G3)
    # 1.7.1: a device with a driver bound would be asked for itself (tests/test_e3t_goggles3.py); this one has none
    rig.on_hand_over = lambda: setattr(rig, 'nodes', pnp_nodes(driver='', **back))
    out = rig.both()
    assert 'Nothing was sent to them' in out and only_asked(rig, 1)


def test_the_same_goggles_come_back(rig):
    """Switched off and on: the same instance id, port and name. Asked again, then the Goggles 3 path."""
    rig.device = Device(G3)
    rig.on_hand_over = lambda: setattr(rig, 'nodes', [])
    assert rig.both() == 'waits'
    rig.nodes, rig.adb_rounds = pnp_nodes(), []
    with pytest.raises(Done):
        rig.goggles3()
    assert rig.handshakes == ['zv902'] and rig.device.got_kinds() == [ASK, ASK]


# ---- two DJI devices --------------------------------------------------------------------------------------

REAL_G3 = dict(bus='Goggles3-753XN9N702FSPF', port='Port_#0007.Hub_#0002', inst=OTHER_INST)


@pytest.mark.parametrize('first', [True, False])
def test_e3t_next_to_a_real_goggles3(rig, first):
    """The real one is taken by its name, as before; the e3t gets nothing at all."""
    e3t, real = pnp_nodes(), pnp_nodes(**REAL_G3)
    rig.device, rig.nodes = Device(G3), e3t + real if first else real + e3t
    assert rig.both() == 'handshake'
    assert not hand_over.active() and rig.device.got_kinds() == [] and rig.handshakes == ['zv902']
    assert rig.usb0_calls == [(REAL_G3['bus'], True)]                # only the node that reports the real one's name


@pytest.mark.parametrize('first', [True, False])
@pytest.mark.parametrize('bus', ['e3t-OTHER', E3T, 'GogglesIntegra-1'])
def test_e3t_next_to_an_integra(rig, first, bus):
    a, b = pnp_nodes(), pnp_nodes(bus=bus, port='Port_#0007.Hub_#0002', inst=OTHER_INST)
    rig.device, rig.nodes = Device(G3), a + b if first else b + a
    assert 'More than one DJI device is on USB' in rig.both()
    assert not hand_over.active() and rig.device.got_kinds() == []


@pytest.mark.parametrize('first', [True, False])
def test_an_integra_is_plugged_in_after_the_hand_over(rig, first):
    a, b = pnp_nodes(), pnp_nodes(port='Port_#0007.Hub_#0002', inst=OTHER_INST)
    rig.device = Device(G3)
    rig.on_hand_over = lambda: setattr(rig, 'nodes', a + b if first else b + a)
    assert 'Nothing was sent to them' in rig.both()                  # as two such devices on the Goggles 3 path before
    assert only_asked(rig, 1)


def test_a_real_goggles3_is_plugged_in_after_the_hand_over(rig):
    rig.device = Device(G3)
    rig.on_hand_over = lambda: setattr(rig, 'nodes', pnp_nodes() + pnp_nodes(**REAL_G3))
    assert rig.both() == 'handshake'
    assert rig.usb0_calls == [(REAL_G3['bus'], True)] and rig.device.got_kinds() == [ASK]      # e3t: the first one only


# ---- never a driver ---------------------------------------------------------------------------------------

@pytest.mark.parametrize('tags', [('rndis', 'storage'), ()], ids=['whole', 'half-built list: verdict unknown'])
def test_no_driver_after_the_hand_over_is_never_set_up(rig, tags):
    rig.device = Device(G3)
    rig.on_hand_over = lambda: setattr(rig, 'nodes', pnp_nodes(driver='', tags=tags))
    out = rig.both()
    assert 'No driver was changed on this PC' in out and rig.setups == [] and only_asked(rig, 1)
    assert len(rig.adb_rounds) == 5                                  # Windows got its time to settle first


@pytest.mark.parametrize('service', ['', 'USBSTOR'])
def test_the_service_mode_interface_gets_no_driver_either(rig, service):
    """Service mode, or the Integra layout while Windows still builds it (MI_00 and MI_02 only)."""
    rig.device, rig.rounds = Device(G3), 400
    assert rig.bridge() is False
    rig.nodes = [n for n in pnp_nodes(tags=('storage',)) if n['mi'] in (None, 2)]
    rig.nodes[1].update(service=service, cls='', name='MI02', problem=28)
    with pytest.raises(sl.Fatal):
        rig.goggles3()
    assert rig.clock > 100 and rig.setups == [] and only_asked(rig, 1)


# ---- --goggles <name> (the window passes it with a Quality chip) ------------------------------------------

def adb_mode(dev):
    nodes = [dict(n, name='ADB Interface', service='WINUSB') for n in dev['nodes'] if n['mi'] == 2]
    return dict(dev, nodes=nodes, layout={2: 'adb'}, code=None, verdict='unknown')


def test_the_named_device_is_found_in_service_mode(rig, monkeypatch):
    monkeypatch.setattr(deploy, 'PNP_LIST', True)
    dev, adb = entry(), deploy.Adb('adb.exe')
    adb.seen = {}
    monkeypatch.setattr(winpnp, 'dji_devices', lambda nodes=None: [adb_mode(dev)])
    one = [('987654321ABCDEF', '3')]
    assert adb._tie_to_bus_name(E3T, one) == []                      # as before: an e3t nobody asked
    assert hand_over.accept(dev)
    assert adb._tie_to_bus_name(E3T, one) == one
    elsewhere = dict(adb_mode(dev), port='Port_#0009.Hub_#0002')
    monkeypatch.setattr(winpnp, 'dji_devices', lambda nodes=None: [elsewhere])
    assert adb._tie_to_bus_name(E3T, one) == []
    real = adb_mode(entry(**REAL_G3)) | dict(code='zv902', verdict='zv902')
    monkeypatch.setattr(winpnp, 'dji_devices', lambda nodes=None: [adb_mode(dev), real])
    with pytest.raises(dp.TwoGoggles):
        adb._tie_to_bus_name(E3T, one)


# ---- the store, and one session ---------------------------------------------------------------------------

def test_what_is_kept_is_one_device():
    dev = entry()
    try:
        assert hand_over.accept(dev) and hand_over.is_this(dev, [dev])
        assert not hand_over.is_this(dev, [dev, entry(**REAL_G3)])
        for other in (dict(dev, code='zv901'), dict(dev, verdict='unknown'), dict(dev, instance_id=OTHER_INST),
                      dict(dev, port=''), dict(dev, bus_name='e3t')):
            assert not hand_over.is_this(other, [other])
        for bad in (dict(dev, code='zv901'), dict(dev, code='zv902', verdict='zv902'), dict(dev, verdict='unknown'),
                    dict(dev, instance_id='')):
            assert not hand_over.accept(bad) and not hand_over.active()
        assert hand_over.accept(dev)
        hand_over.forget()
        assert not hand_over.is_this(dev, [dev])
    finally:
        hand_over.forget()


def test_main_forgets_and_leaves_the_bridge_options_out(monkeypatch):
    seen = dict(forgotten=None, options=None)
    for name in ('start_log', 'cli_console', 'show_start_notice', 'feedback_start', 'bridge_import_stop'):
        monkeypatch.setattr(sl, name, lambda: None)
    for name in ('take_instance_guard', 'update_check_at_start', 'display_check_at_start', 'log_only'):
        monkeypatch.setattr(sl, name, lambda arg: None)
    monkeypatch.setattr(sl, 'say', lambda text='': None)
    monkeypatch.setattr(sl.os, 'name', 'nt')
    monkeypatch.setattr(sl, 'take_analog_lock', lambda: None)  # lock L (rule L, 171) is pinned in test_tg_coexist_final_fix.py; here it would build a WindowsPath on Linux

    def bridge_path(argv):
        seen['forgotten'] = not hand_over.active()
        return not (hand_over.accept(entry()) if seen['hand'] else True)

    def sender_args(argv, options):
        seen['options'] = list(options)
        raise Done()
    monkeypatch.setattr(sl, 'bridge_path', bridge_path)
    monkeypatch.setattr(sl, 'sender_args', sender_args)
    argv = [FLAG, '--fps=60', '--encoder=nvenc', '--bridge-bitrate-mbps=16', '--no-match-display']
    for seen['hand'], want in ((True, ['--no-match-display']), (False, ['--fps=60', '--encoder=nvenc', '--no-match-display'])):
        hand_over.accept(entry())         # left from a session before, in the same window
        with pytest.raises(Done):
            sl.main(list(argv))
        assert seen['forgotten'] and seen['options'] == want, seen
    hand_over.forget()


# ---- review 3 M1: the program window's flag is in main()'s options, not in sys.argv ----------------------------

class WindowHooks:
    """The three hooks of gui/stream.py WindowHooks, minimal: main()'s own rounds, its own argv."""

    def instance_guard(self, argv):
        return None

    def stream(self, argv, adb, args, deploy_, eyepiece_pc):
        return sl.stream_rounds(argv, adb, args, deploy_, eyepiece_pc, hooks=self)

    def park(self):
        pass

    def ask(self, prompt):
        raise AssertionError(prompt)


def window_main(rig, options, sys_argv=()):
    """sl.main(options, hooks) as gui/stream.py runs it: in-process, sys.argv the window's own and not swapped. The steps
    before the goggles are fakes; bridge_path() and reach_service_mode() are the real ones over the rig, the latter
    with the bridge_run that the real stream_rounds() passes."""
    import deadman
    m = rig.mp
    m.setattr(sys, 'argv', ['ShramkoGogglesLink.exe', *sys_argv])
    m.setattr(sl.os, 'name', 'nt')
    m.setattr(sl, 'take_analog_lock', lambda: None)  # lock L (rule L, 171) is pinned in test_tg_coexist_final_fix.py; here it would build a WindowsPath on Linux
    # the analog gate (review 7f) is pinned in test_stream_gate_order.py and test_analog_keep_per_goggles.py; here it
    # would read the real analog folder (%LOCALAPPDATA%, else the home folder), on Linux through os.name 'nt'
    m.setattr(sl, 'analog_gate', lambda bus=None: None)
    m.setattr(sl, 'FB', dict(sl.FB))
    m.setattr(deploy, 'SESSION', {})
    for name in ('start_log', 'show_start_notice', 'feedback_start', 'bridge_import_stop', 'sampler_start',
                 'sampler_stop', 'quick_edit_off', 'update_check_at_start', 'display_check_at_start', 'sim_cap_leftover',
                 'monitor_option', 'watch_screen'):
        m.setattr(sl, name, lambda *a, **k: None)
    m.setattr(sl, 'sender_args', lambda argv, options: types.SimpleNamespace())
    m.setattr(sl, 'play360_option', lambda parsed: None)
    m.setattr(sl, 'tune_before_goggles', lambda options: options)
    m.setattr(deploy, 'find_adb', lambda: 'adb')
    m.setattr(deploy, 'Adb', lambda path: object())
    m.setattr(deadman, 'install', lambda *a, **k: None)
    passed = []
    m.setattr(sl, 'reach_service_mode',
              lambda adb, first=True, bridge_run=False: passed.append(bridge_run) or rig.goggles3(bridge_run))
    try:
        sl.main(list(options), WindowHooks())
        out = 'returned'
    except Done:
        out = 'handshake' if rig.handshakes else 'waits'
    except sl.Fatal as e:
        out = str(e)
    return out, passed


@pytest.mark.skipif(sys.platform != 'win32', reason='window_main runs the program window\'s in-process start '
                    '(gui/stream.py), which exists only on Windows; on Linux the flagged start never reaches the '
                    'service-mode step under the os.name patch (CI ubuntu b4197d3). Runs in the windows-2022 job.')
def test_window_flag_in_options_only_gives_the_flagged_refusal(rig):
    """Start Goggles 2 / Integra (gui/goggles.py, gui/home.py) puts the flag in options only; ZV902, then ZV901."""
    rig.device = Device(G3, INTEGRA)
    out, passed = window_main(rig, [FLAG])
    assert passed == [True]
    assert 'This program did not use service mode on it' in out
    assert 'unplug them, plug them in' in out and 'Start Goggles 2 / Integra' not in out and FLAG not in out
    assert only_asked(rig, 2)


@pytest.mark.skipif(sys.platform != 'win32', reason='window_main runs the program window\'s in-process start '
                    '(gui/stream.py), which exists only on Windows; on Linux the flagged start never reaches the '
                    'service-mode step under the os.name patch (CI ubuntu b4197d3). Runs in the windows-2022 job.')
def test_window_flag_in_options_only_flags_the_layout_refusal_too(rig):
    """not_goggles3_text after a hand-over (an Integra plugged in next to it), from main() with the flag in options."""
    a, b = pnp_nodes(), pnp_nodes(port='Port_#0007.Hub_#0002', inst=OTHER_INST)
    rig.device = Device(G3)
    rig.on_hand_over = lambda: setattr(rig, 'nodes', a + b)
    out, passed = window_main(rig, [FLAG])
    assert passed == [True] and 'Nothing was sent to them' in out
    assert 'unplug them, plug them in' in out and 'Start Goggles 2 / Integra' not in out


def test_flag_in_sys_argv_only_gives_the_plain_text(rig):
    """A window started with --experimental-bridge keeps it in sys.argv; Home's Start strips it from options."""
    rig.nodes = pnp_nodes(driver='')       # 1.7.1: with a driver bound the e3t would be asked first (test_e3t_goggles3)
    rig.device = Device(G3)
    out, passed = window_main(rig, [], sys_argv=[FLAG])
    assert passed == [False] and 'Nothing was sent to them' in out
    assert 'Start Goggles 2 / Integra' in out and 'unplug them, plug them in' not in out
    assert rig.device.got_kinds() == []


@pytest.mark.parametrize('dev', ['zv901', 'zv900'])
def test_the_two_refusals_never_read_sys_argv(monkeypatch, dev):
    monkeypatch.setattr(sys, 'argv', ['ShramkoGogglesLink.exe', FLAG])
    with pytest.raises(sl.Fatal) as e:
        sl.refuse_service_mode({'refused': True, 'device_id': dev})
    assert 'Start Goggles 2 / Integra' in str(e.value) and 'unplug them' not in str(e.value)
    assert 'Start Goggles 2 / Integra' in sl.not_goggles3_text('e3t-FAKE', dev)
    flagged = sl.not_goggles3_text('e3t-FAKE', dev, True)
    assert 'unplug them, plug them in' in flagged and 'Start Goggles 2 / Integra' not in flagged
