"""The tinkerglass mode uses one device, chosen by its name on the bus (rule 3), and opens nothing else.

- Windows: from PnP nodes (the shape winpnp.usb_nodes returns), the goggles whose nodes carry REV_0540; the one on
  USB, or the one --goggles names; two and no name: TwoTinkerglass, nothing opened. An interface path counts only
  when its node's parent is the chosen device's composite node.
- Linux / macOS: PyUSB devices with bcdDevice 0x0540, the same rule; an unreadable active configuration is an error,
  never a set_configuration().
- goggles_link opens control 1 and video on the device the launcher chose; the launcher stops on two with one line.
No device and no real USB read: nodes, paths, devices and pipes are made up here.
"""
from types import SimpleNamespace

import pytest

import goggles_link as gl
import tg_usb
import tinkerglass_mode as tm

import shramko_goggles_link as sl  # noqa: E402

PREFIX = 'USB\\VID_2CA3&PID_0020'
TG_GUID = tg_usb.TG_GUID.lower()


def _node(inst, bus_name='', parent='USB\\ROOT_HUB30\\X', rev=0x0540, service='usbccgp', name='USB Composite Device'):
    import winpnp
    vid, pid, mi = winpnp._ids(inst)
    hw = 'USB\\VID_2CA3&PID_0020&REV_%04X' % rev + ('&MI_%02X' % mi if mi is not None else '')
    return dict(id=inst, vid=vid, pid=pid, mi=mi, service=service, cls='USBDevice', name=name, bus_name=bus_name,
                problem=0, parent=parent, location='', hwids=[hw, PREFIX])


def _goggles(tail, bus_name, tag, rev=0x0540):
    """One goggles: the composite node and, in tinkerglass' USB mode, its interfaces 0, 1 and 9 on WinUSB."""
    parent = '%s\\%s' % (PREFIX, tail)
    nodes = [_node(parent, bus_name, rev=rev)]
    for mi in ((0, 1, 9) if rev == 0x0540 else (3, 4)):
        nodes.append(_node('%s&MI_%02d\\7&%s&0&%04d' % (PREFIX, mi, tag, mi), parent=parent, rev=rev,
                           service='WinUSB' if rev == 0x0540 else 'libusb0_device', name='tinkerglass'))
    return nodes


def _path(node):
    """The device-interface path Windows gives an interface node under tinkerglass' GUID."""
    return '\\\\?\\' + node['id'].lower().replace('\\', '#') + '#' + TG_GUID


A = _goggles('AAA', 'Goggles3-AAA', '1111aaaa')
B = _goggles('BBB', 'Goggles3-BBB', '2222bbbb')
STOCK_INTEGRA = _goggles('CCC', 'DJI Goggles Integra-CCC', '3333cccc', rev=0x0504)


def test_the_path_names_its_node():
    n = A[2]
    assert tg_usb.path_instance(_path(n)) == n['id'].upper()


def test_windows_takes_the_one_goggles_in_tinkerglass_mode(monkeypatch):
    monkeypatch.delenv('SHRAMKO_GOGGLES', raising=False)
    d = tg_usb.choose('win32', nodes=A + STOCK_INTEGRA)         # the stock Integra beside it is never a candidate
    assert d.key == A[0]['id'].upper() and d.name == 'Goggles3-AAA'


def test_windows_refuses_two_and_opens_nothing(monkeypatch):
    monkeypatch.delenv('SHRAMKO_GOGGLES', raising=False)
    made = []
    with pytest.raises(tg_usb.TwoTinkerglass) as e:
        tg_usb.open_interface(tg_usb.PROTO_VIDEO, platform='win32', nodes=A + B,
                              paths=[_path(n) for n in A[1:] + B[1:]], pipe=lambda *a: made.append(a))
    assert made == []                                           # not one interface opened
    assert 'Goggles3-AAA' in str(e.value) and 'Goggles3-BBB' in str(e.value) and '--goggles' in str(e.value)


class _Pipe:
    """A WinUsbPipe that opens nothing: interface 9 is the video one, the others answer another protocol."""
    opened = []

    def __init__(self, path, what):
        self.path, self.what = path, what
        self.ep_in = self.ep_out = 0x81

    def open(self):
        _Pipe.opened.append(self.path)
        proto = tg_usb.PROTO_VIDEO if '&mi_09' in self.path else tg_usb.PROTO_CONTROL0
        return tg_usb.TG_CLASS, tg_usb.TG_SUBCLASS, proto

    def close(self):
        pass


def test_windows_opens_interfaces_of_the_named_goggles_only(monkeypatch):
    monkeypatch.setenv('SHRAMKO_GOGGLES', 'Goggles3-BBB')       # --goggles Goggles3-BBB
    _Pipe.opened = []
    paths = [_path(n) for n in A[1:] + B[1:]]                   # A's interfaces are listed first
    p = tg_usb.open_interface(tg_usb.PROTO_VIDEO, platform='win32', nodes=A + B, paths=paths, pipe=_Pipe)
    assert p.path == _path(B[3]) and _Pipe.opened                # B's video interface
    assert not any('1111aaaa' in o for o in _Pipe.opened)       # nothing of A was opened, not even to look
    monkeypatch.setenv('SHRAMKO_GOGGLES', 'Goggles3-ZZZ')
    with pytest.raises(tg_usb.NotInTinkerglassMode):
        tg_usb.choose('win32', nodes=A + B)


def test_the_device_of_the_round_must_still_be_the_chosen_one(monkeypatch):
    monkeypatch.delenv('SHRAMKO_GOGGLES', raising=False)
    a = tg_usb.choose('win32', nodes=A)
    _Pipe.opened = []
    with pytest.raises(tg_usb.NotInTinkerglassMode):            # B alone on USB now: not the device of this round
        tg_usb.open_interface(tg_usb.PROTO_VIDEO, device=a, platform='win32', nodes=B,
                              paths=[_path(n) for n in B[1:]], pipe=_Pipe)
    assert _Pipe.opened == []


def _dev(bus, address, configured=True):
    calls = []

    def active():
        calls.append('get_active_configuration')
        if not configured:
            raise OSError('Configuration not set')
        return []
    return SimpleNamespace(bcdDevice=tg_usb.MODE_BCD, bus=bus, address=address, iProduct=0, calls=calls,
                           get_active_configuration=active,
                           set_configuration=lambda *a: calls.append('set_configuration'))


def test_pyusb_refuses_two_and_never_sets_a_configuration(monkeypatch):
    monkeypatch.delenv('SHRAMKO_GOGGLES', raising=False)
    with pytest.raises(tg_usb.TwoTinkerglass):
        tg_usb.choose('linux', devices=[_dev(1, 4), _dev(1, 7)])
    d = _dev(1, 4, configured=False)
    with pytest.raises(tg_usb.UsbGone) as e:
        tg_usb.open_interface(tg_usb.PROTO_VIDEO, platform='darwin', devices=[d])
    assert d.calls == ['get_active_configuration'] and 'nothing was changed' in str(e.value)


def test_pyusb_takes_the_named_one(monkeypatch):
    a, b = _dev(1, 4), _dev(2, 9)
    names = {id(a): 'DJI Goggles 3-AAA', id(b): 'DJI Goggles 3-BBB'}
    monkeypatch.setattr(tg_usb, '_product', lambda dev: names[id(dev)])
    monkeypatch.setenv('SHRAMKO_GOGGLES', 'DJI Goggles 3-BBB')     # the whole name (review 39 m3)
    assert tg_usb.choose('linux', devices=[a, b]).key == ('usb', 2, 9)


def test_control_and_video_are_opened_on_the_device_of_the_round(monkeypatch):
    seen = []
    monkeypatch.setattr(tg_usb, 'open_interface', lambda proto, device=None: seen.append((proto, device)) or 1 / 0)
    dev = tg_usb.TgDevice('USB\\X', 'Goggles3-AAA')
    gl.use_device(dev)
    try:
        with pytest.raises(ZeroDivisionError):
            gl.ControlClient().opener()
        assert seen == [(tg_usb.PROTO_CONTROL1, dev)]
    finally:
        gl.use_device(None)


def test_two_goggles_are_a_permanent_refusal_for_the_sender(monkeypatch):
    class C:
        def launch(self, *a, **k):
            raise tg_usb.TwoTinkerglass(['Goggles3-AAA', 'Goggles3-BBB'])

    def two(*a, **k):        # A3: the video interface is opened (and the goggles chosen) before the Launch
        raise tg_usb.TwoTinkerglass(['Goggles3-AAA', 'Goggles3-BBB'])
    monkeypatch.setattr(gl, 'control', lambda: C())
    monkeypatch.setattr(tg_usb, 'open_interface', two)
    with pytest.raises(gl.TinkerglassError) as e:
        gl.open_tinkerglass(log=lambda *a: None)
    assert e.value.permanent and 'Goggles3-BBB' in str(e.value)


def test_the_launcher_stops_on_two_with_one_line(monkeypatch):
    said, runs = [], []
    monkeypatch.setattr(sl, 'say', lambda text='', mark=True: said.append(text))
    monkeypatch.setattr(sl, 'log_only', lambda text='', mark=True: None)
    monkeypatch.setattr(sl, 'set_phase', lambda phase: None)
    monkeypatch.setattr(tm, 'present', lambda log=None: True)

    def two():
        raise tg_usb.TwoTinkerglass(['Goggles3-AAA', 'Goggles3-BBB'])
    monkeypatch.setattr(tm, 'choose', two)
    pc = SimpleNamespace(run=lambda *a, **k: runs.append(a))
    with pytest.raises(sl.Fatal) as e:
        sl.tinkerglass_rounds([], SimpleNamespace(), pc)
    assert runs == [] and 'Goggles3-AAA' in str(e.value) and '--goggles' in str(e.value)
