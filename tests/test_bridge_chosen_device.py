"""The Goggles 2 / Integra path opens the CHOSEN device when other DJI devices are on USB (lane 171-multi-bridge, GAP 2).

Upstream's own ControlUsb and select_control_device run unchanged (goggles-bridge at the pin); only PyUSB's
usb.core.find and upstream's get_backend are replaced, so the backend list is made of fake libusb0 nodes. Each fake
physical device records every call any of its nodes gets: string descriptor requests (ctrl_transfer), claim, write,
read, dispose. No USB device, no PnP query, no process list.

Proven here:
- with a Goggles 3 beside (stock mode with the Integra's interface layout, or service mode) and the Integra chosen,
  only the Integra is claimed and written to; the Goggles 3 gets standard GET_DESCRIPTOR string requests at most
  (stock) or nothing at all (service mode), whatever the order of the backend list;
- no choice with several DJI devices: refused with the choose text, nothing asked of any device;
- two devices answering to the choice (PnP), or two control interfaces reporting the chosen name (backend): refused,
  nothing claimed or written;
- the chosen device answering as Goggles 3 (or another model) is closed and refused after the identity request alone;
- a name that cannot be read refuses; the chosen device without a control interface now is waited for (no attempt);
- one DJI device on USB: no string request at all (the D5 path as before);
- an opener that cannot pick by name is refused with several devices; run_bridge takes the choice from --goggles.
"""
import array
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'orchestrator'))
sys.path.insert(0, str(ROOT))

import bridge_goggles2 as bridge  # noqa: E402
import duml  # noqa: E402

UPSTREAM = (bridge.upstream_root() / 'goggles_bridge' / 'engine.py').is_file()
needs_upstream = pytest.mark.skipif(not UPSTREAM, reason='goggles-bridge not fetched (scripts/fetch_upstreams.ps1)')

FLAG = '--experimental-bridge'
PROBE_SEQ = 0x2700
E3T, G3 = 'e3t-1581F5FAA2', 'Goggles3-1581F5FAA2'       # Goggles 3 and Integra share the serial
PORT_I, PORT_G = 'Port_#0003.Hub_#0002', 'Port_#0004.Hub_#0002'
CONTROL, BULK = (0xFF, 0x43, 0x01), (0xFF, 0xFF, 0x00)
INTEGRA_LAYOUT = [(3, BULK), (4, CONTROL), (5, BULK), (6, BULK), (7, BULK)]   # Goggles 3 in stock mode too
SERVICE_LAYOUT = [(0, (0x02, 0x02, 0x01)), (2, (0xFF, 0x42, 0x01))]            # Goggles 3 in service mode
CHOOSE = 'choose one with --goggles <name>'
TOUCH = {'claim', 'write', 'read'}


def reply(text, seq):
    body = bytes([0x3C, 0x2A, seq & 0xFF, seq >> 8, 0xC0, 0x00, 0xFF, 0x00]) + text
    return bytes(duml.frame(body))


class Ctx:
    """PyUSB's device._ctx as usb.util.claim_interface / dispose_resources use it."""

    def managed_claim_interface(self, dev, intf):
        dev.log('claim', intf)

    def managed_release_interface(self, dev, intf):
        dev.log('release', intf)

    def dispose(self, dev, close_handle=True):
        dev.log('dispose')


class Node:
    """One libusb0 node (one interface) of a fake physical device, as upstream's backend list holds it."""

    def __init__(self, phys, mi, cls):
        self.phys, self.mi = phys, mi
        self.idVendor, self.idProduct, self.iProduct = 0x2CA3, 0x0020, 11     # DJI's driver: 'BULK Interface'
        out, inn = (0x04, 0x85) if cls == CONTROL else (mi, 0x80 | mi)
        eps = [types.SimpleNamespace(bEndpointAddress=a, bmAttributes=2, wMaxPacketSize=512) for a in (out, inn)]

        class Intf(list):
            pass
        intf = Intf(eps)
        intf.bInterfaceNumber, intf.bAlternateSetting = mi, 0
        intf.bInterfaceClass, intf.bInterfaceSubClass, intf.bInterfaceProtocol = cls
        self.configs = [[intf]]
        self._ctx = Ctx()

    def log(self, *what):
        self.phys.calls.append((self.mi,) + what)

    def __iter__(self):
        return iter(self.configs)

    @property
    def langids(self):
        import usb.util
        return usb.util.get_langids(self)

    def ctrl_transfer(self, bmRequestType, bRequest, wValue=0, wIndex=0, data_or_wLength=None, timeout=None):
        self.log('ctrl', bmRequestType, bRequest, wValue)
        import usb.core
        if self.phys.mute:
            raise usb.core.USBTimeoutError('Operation timed out')
        index = wValue & 0xFF
        if (bmRequestType, bRequest, wValue >> 8) != (0x80, 6, 3):
            raise usb.core.USBError('not a string descriptor request')
        if index == 0:
            return array.array('B', [4, 3, 0x09, 0x04])
        text = self.phys.strings.get(index)
        if text is None:
            raise usb.core.USBError('Pipe error')
        raw = text.encode('utf-16-le')
        return array.array('B', bytes([2 + len(raw), 3]) + raw)

    def is_kernel_driver_active(self, intf):
        return False

    def write(self, ep, data, timeout=None):
        data = bytes(data)
        self.log('write', ep, data)
        if data[9:11] == b'\x00\xff':
            self.phys.pending.append(reply(self.phys.answer, data[6] | data[7] << 8))
        return len(data)

    def read(self, ep, size, timeout=None):
        self.log('read', ep)
        return array.array('B', self.phys.pending.pop(0) if self.phys.pending else b'')


class Phys:
    """A fake physical DJI device: its libusb0 nodes, its string table (the product string at index 2 is its PnP bus
    name) and the identity it answers. `calls`: (mi, kind, ...) for every call any node got."""

    def __init__(self, name, layout=INTEGRA_LAYOUT, answer=b'E3T ZV901 AC', mute=False):
        self.name, self.answer, self.mute = name, answer, mute
        self.strings = {2: name, 11: 'BULK Interface'}
        self.calls, self.pending = [], []
        self.nodes = [Node(self, mi, cls) for mi, cls in layout]

    def kinds(self):
        return {c[1] for c in self.calls}

    def writes(self):
        return [c[3] for c in self.calls if c[1] == 'write']

    def only_descriptor_reads(self):
        """True when every call was a standard GET_DESCRIPTOR of a string, or letting the handle go."""
        return all(c[1] == 'dispose' or (c[1] == 'ctrl' and c[2:4] == (0x80, 6) and c[4] >> 8 == 3)
                   for c in self.calls)


def pnp_dev(bus_name, port, verdict='not_zv902'):
    return dict(bus_name=bus_name, port=port, instance_id='USB\\VID_2CA3&PID_0020\\' + bus_name, code=None,
                verdict=verdict)


@pytest.fixture
def rig(monkeypatch):
    """Real upstream ControlUsb over a backend list of fake nodes: rig.backend (nodes in enumeration order)."""
    if not UPSTREAM:
        pytest.skip('goggles-bridge not fetched (scripts/fetch_upstreams.ps1)')
    import usb.core
    up = bridge.load_upstream()
    state = types.SimpleNamespace(up=up, backend=[])
    monkeypatch.setattr(up.usb, 'get_backend', lambda dll_path=None: 'fake backend')
    monkeypatch.setattr(usb.core, 'find', lambda find_all=False, backend=None, **kw: iter(list(state.backend)))
    monkeypatch.delenv('SHRAMKO_GOGGLES', raising=False)
    return state


def factory_for(rig, pnp_list, choice, bus_name=E3T, port=PORT_I):
    return bridge.transport_factory(rig.up, bus_name, port, None, pnp=lambda: list(pnp_list), choice=choice,
                                    assistant=lambda: [])


BOTH = [pnp_dev(G3, PORT_G, verdict='zv902'), pnp_dev(E3T, PORT_I)]


# ---- the chosen Integra opens; the Goggles 3 beside never gets a DUML packet ---------------------------------------

@needs_upstream
@pytest.mark.parametrize('g3_first', [True, False])
@pytest.mark.parametrize('g3_layout', ['stock', 'service'])
def test_chosen_integra_opens_and_goggles3_beside_gets_descriptor_reads_only(rig, g3_first, g3_layout):
    integra = Phys(E3T)
    g3 = Phys(G3, INTEGRA_LAYOUT if g3_layout == 'stock' else SERVICE_LAYOUT, answer=b'E3T ZV902')
    rig.backend = g3.nodes + integra.nodes if g3_first else integra.nodes + g3.nodes
    upstream_select = rig.up.usb.select_control_device
    t = factory_for(rig, BOTH, E3T)('x.dll')
    assert t.stage == 2
    assert integra.writes() == [duml.identity_pkt(PROBE_SEQ)] and (4, 'claim', 4) in integra.calls
    assert {c[0] for c in integra.calls if c[1] in TOUCH} == {4}          # the control interface only
    assert not g3.kinds() & TOUCH and g3.only_descriptor_reads()
    assert g3.calls if g3_layout == 'stock' else g3.calls == []         # service mode: no control node, not asked
    assert rig.up.usb.select_control_device is upstream_select          # upstream's selector is put back
    t.close()
    assert (4, 'dispose') in integra.calls and not g3.kinds() & TOUCH


@needs_upstream
def test_short_choice_names_the_one_device_it_matches(rig):
    integra, g3 = Phys(E3T), Phys(G3, answer=b'E3T ZV902')
    rig.backend = g3.nodes + integra.nodes
    assert factory_for(rig, BOTH, 'E3T')('x.dll').stage == 2
    assert integra.writes() == [duml.identity_pkt(PROBE_SEQ)] and not g3.kinds() & TOUCH


# ---- ambiguity of any kind: refused, nothing sent -------------------------------------------------------------------

@needs_upstream
def test_no_choice_with_several_devices_refuses_with_the_choose_text(rig):
    a, b = Phys(E3T), Phys('wm170-1581F4XYZ')
    rig.backend = a.nodes + b.nodes
    factory = factory_for(rig, [pnp_dev(E3T, PORT_I), pnp_dev('wm170-1581F4XYZ', PORT_G)], '')
    with pytest.raises(bridge.DeviceRefused) as e:
        factory('x.dll')
    assert CHOOSE in str(e.value) and 'Nothing was sent' in str(e.value)
    assert a.calls == [] and b.calls == []


@needs_upstream
@pytest.mark.parametrize('choice, names', [(E3T, [E3T, E3T]), ('e3t', [E3T, 'e3t-OTHER'])])
def test_two_devices_answering_to_the_choice_refuse_before_any_open(rig, choice, names):
    a, b = Phys(names[0]), Phys(names[1])
    rig.backend = a.nodes + b.nodes
    factory = factory_for(rig, [pnp_dev(names[0], PORT_I), pnp_dev(names[1], PORT_G)], choice)
    with pytest.raises(bridge.DeviceRefused) as e:
        factory('x.dll')
    assert 'cannot tell which one' in str(e.value)
    assert a.calls == [] and b.calls == []


@needs_upstream
def test_two_control_interfaces_reporting_the_chosen_name_refuse_without_a_claim(rig):
    integra = Phys(E3T)
    charger_boot = Phys(E3T, answer=b'E3T ZV902')          # a Goggles 3 in its charger boot calls itself e3t too
    rig.backend = charger_boot.nodes + integra.nodes
    with pytest.raises(bridge.DeviceRefused) as e:
        factory_for(rig, BOTH, E3T)('x.dll')                # PnP still shows the Goggles 3 by its own name
    assert 'cannot tell which one' in str(e.value)
    for dev in (integra, charger_boot):
        assert not dev.kinds() & TOUCH and dev.only_descriptor_reads() and (4, 'dispose') in dev.calls


@needs_upstream
def test_a_name_that_cannot_be_read_refuses(rig):
    g3 = Phys(G3, answer=b'E3T ZV902', mute=True)          # its control interface does not answer string requests
    rig.backend = g3.nodes
    with pytest.raises(bridge.DeviceRefused) as e:
        factory_for(rig, BOTH, E3T)('x.dll')
    assert 'could not be read' in str(e.value) and not g3.kinds() & TOUCH


@needs_upstream
def test_the_chosen_device_without_a_control_interface_is_waited_for(rig):
    integra = Phys(E3T, layout=[(3, BULK), (5, BULK)])     # not in Virtual Flight mode yet
    g3 = Phys(G3, answer=b'E3T ZV902')
    rig.backend = g3.nodes + integra.nodes
    factory = factory_for(rig, BOTH, E3T)
    with pytest.raises(rig.up.usb.DeviceNotFoundError):
        factory('x.dll')                                    # upstream's own "waiting" error: the engine retries
    assert factory.state['failed'] == 0 and factory.state['refused'] is None
    assert integra.calls == [] and not g3.kinds() & TOUCH and g3.only_descriptor_reads()


@needs_upstream
def test_the_chosen_device_gone_is_no_attempt(rig):
    g3 = Phys(G3, answer=b'E3T ZV902')
    rig.backend = g3.nodes
    factory = factory_for(rig, [pnp_dev(G3, PORT_G, verdict='zv902'), pnp_dev('wm170-X', 'Port_#0001')], E3T)
    with pytest.raises(rig.up.usb.UsbTransportError):
        factory('x.dll')
    assert factory.state['failed'] == 0 and g3.calls == []


# ---- after the open: the identity decides ---------------------------------------------------------------------------

@needs_upstream
@pytest.mark.parametrize('answer, refused', [(b'E3T ZV902', 'Goggles3Answered'), (b'E3T ZV999', 'IdentityRefused')])
def test_the_chosen_device_answering_as_another_model_is_closed_and_refused(rig, answer, refused):
    chosen, g3 = Phys(E3T, answer=answer), Phys(G3, answer=b'E3T ZV902')
    rig.backend = g3.nodes + chosen.nodes
    with pytest.raises(getattr(bridge, refused)):
        factory_for(rig, BOTH, E3T)('x.dll')
    assert chosen.writes() == [duml.identity_pkt(PROBE_SEQ)] and (4, 'dispose') == chosen.calls[-1][:2]
    assert not g3.kinds() & TOUCH and g3.only_descriptor_reads()


@needs_upstream
def test_ask_model_first_takes_the_chosen_device_only(rig):
    integra, g3 = Phys(E3T), Phys(G3, answer=b'E3T ZV902')
    rig.backend = g3.nodes + integra.nodes
    opener = bridge.control_opener(rig.up, bus_name=E3T)
    dev = pnp_dev(E3T, PORT_I)
    found = bridge.ask_model_first(dev, lambda: list(BOTH), opener, 'x.dll', lambda t: None, choice=E3T)
    assert found.code == 'ZV901' and integra.writes() == [duml.identity_pkt(PROBE_SEQ)]
    assert not g3.kinds() & TOUCH and g3.only_descriptor_reads()
    with pytest.raises(bridge.DeviceRefused, match='choose one'):
        bridge.ask_model_first(dev, lambda: list(BOTH), opener, 'x.dll', lambda t: None)
    assert len(integra.writes()) == 1


# ---- one DJI device: the D5 path as before, no string request -------------------------------------------------------

@needs_upstream
def test_one_dji_device_gets_no_string_request(rig):
    integra = Phys(E3T)
    rig.backend = integra.nodes
    t = factory_for(rig, [pnp_dev(E3T, PORT_I)], '')('x.dll')
    assert t.stage == 2 and 'ctrl' not in integra.kinds()
    assert integra.writes() == [duml.identity_pkt(PROBE_SEQ)]


def test_an_opener_that_cannot_pick_by_name_is_refused_with_several_devices():
    up = types.SimpleNamespace(usb=types.SimpleNamespace(UsbTransportError=RuntimeError))
    factory = bridge.transport_factory(up, E3T, PORT_I, None, pnp=lambda: list(BOTH), choice=E3T,
                                       open_inner=lambda dll: pytest.fail('opened'), assistant=lambda: [])
    with pytest.raises(bridge.DeviceRefused, match='cannot open'):
        factory('x.dll')


# ---- fix round of the review (R2 handle, R3 words) ------------------------------------------------------------------

@needs_upstream
def test_the_name_hit_is_let_go_when_upstreams_selector_raises(rig, monkeypatch):
    integra, g3 = Phys(E3T), Phys(G3, answer=b'E3T ZV902')
    rig.backend = g3.nodes + integra.nodes

    def full_speed(devices):                                # upstream's LinkSpeedError / RuntimeError after the pick
        raise RuntimeError('USB link is full-speed (12 Mbps)')
    monkeypatch.setattr(rig.up.usb, 'select_control_device', full_speed)
    with pytest.raises(RuntimeError, match='full-speed'):
        factory_for(rig, BOTH, E3T)('x.dll')
    assert (4, 'dispose') in integra.calls and not integra.kinds() & TOUCH and integra.only_descriptor_reads()
    assert not g3.kinds() & TOUCH and rig.up.usb.select_control_device is full_speed


@needs_upstream
def test_a_choice_that_names_no_device_on_usb_says_which_device_is_gone(rig, tmp_path):
    integra, g3 = Phys(E3T), Phys(G3, answer=b'E3T ZV902')
    rig.backend = g3.nodes + integra.nodes
    other = 'wm170-1581F4XYZ'
    with pytest.raises(getattr(rig.up.usb, 'UsbTransportError', bridge.BridgeError)) as e:
        factory_for(rig, BOTH, other)('x.dll')              # two DJI devices are there: not "no DJI device"
    assert E3T in str(e.value) and 'no dji device' not in str(e.value).lower()
    opener = bridge.control_opener(rig.up, bus_name=E3T)
    with pytest.raises(bridge.BridgeError) as e:
        bridge.run_bridge(pnp_dev(E3T, PORT_I), [FLAG, '--bridge-probe', '--goggles', other], lambda t='': None,
                          lambda t: None, log_dir=tmp_path, pnp=lambda: list(BOTH), up=rig.up, transport=opener)
    assert 'The DJI device "%s" is not on USB any more' % E3T in str(e.value) and 'Nothing was sent' in str(e.value)
    assert integra.calls == [] and g3.calls == []


# ---- the choice reaches the bridge from --goggles -----------------------------------------------------------------

def test_goggles_choice_reads_the_flag_then_the_window_then_the_environment(monkeypatch):
    monkeypatch.delenv('SHRAMKO_GOGGLES', raising=False)
    monkeypatch.setitem(sys.modules, 'winpnp', types.SimpleNamespace(SELECT={'bus_name': None, 'port': None}))
    assert bridge.goggles_choice([FLAG]) == ''
    assert bridge.goggles_choice([FLAG, '--goggles', ' e3t-1 ']) == 'e3t-1'
    monkeypatch.setenv('SHRAMKO_GOGGLES', 'Goggles3-2')
    assert bridge.goggles_choice([FLAG]) == 'Goggles3-2'
    sys.modules['winpnp'].SELECT['bus_name'] = 'e3t-3'
    assert bridge.goggles_choice([FLAG]) == 'e3t-3'
    assert bridge.goggles_choice([FLAG, '--goggles']) == 'e3t-3'


@needs_upstream
def test_run_bridge_probe_uses_the_choice_of_the_command_line(rig, tmp_path):
    integra, g3 = Phys(E3T), Phys(G3, answer=b'E3T ZV902')
    rig.backend = g3.nodes + integra.nodes
    said = []
    opener = bridge.control_opener(rig.up, bus_name=E3T)
    with pytest.raises(bridge.DeviceRefused, match='choose one'):
        bridge.run_bridge(pnp_dev(E3T, PORT_I), [FLAG, '--bridge-probe'], said.append, lambda t: None,
                          log_dir=tmp_path, pnp=lambda: list(BOTH), up=rig.up, transport=opener)
    assert integra.calls == [] and g3.calls == []
    out = bridge.run_bridge(pnp_dev(E3T, PORT_I), [FLAG, '--bridge-probe', '--goggles', E3T], said.append,
                            lambda t: None, log_dir=tmp_path, pnp=lambda: list(BOTH), up=rig.up, transport=opener)
    assert out['identity'].startswith('E3T ZV901') and integra.writes() == [duml.identity_pkt(PROBE_SEQ)]
    assert not g3.kinds() & TOUCH and g3.only_descriptor_reads()


def test_new_texts_name_no_banned_phrase():
    texts = [bridge.choose_text('a, b'), bridge.same_name_text('e3t', 'x'), bridge.unread_name_text('e3t'),
             bridge.no_pick_text('e3t')]
    for t in texts:
        low = t.lower()
        assert 'nothing was sent' in low and 'unplug the other dji device' in low
        assert not [b for b in ('no root', 'fully reversible', 'no permanent modification') if b in low]
