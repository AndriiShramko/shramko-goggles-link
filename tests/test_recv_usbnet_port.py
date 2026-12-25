"""gui/recv/usbnet.py: choosing the goggles by USB port, against fake pyusb device objects.

Style of tests/test_recv_usbnet.py (that file's FakeGoggles is imported, no USB is opened).
Covers find_goggles(port=...): the text form, the SHRAMKO_USB_PORT pin, one/two/stale/
malformed, and the link and socket passing the choice through.
"""
import errno

import pytest
import usb.core

from gui.recv import usbnet
from test_recv_usbnet import FakeGoggles, usb_calls  # noqa: F401 - the fake device and claim patches of the sibling


def on_port(bus, ports):
    """A fake goggles device at the physical position (bus, port_numbers), as pyusb reports them."""
    device = FakeGoggles()
    device.bus, device.port_numbers = bus, tuple(ports)
    return device


def test_two_goggles_on_one_vid_pid_refuse_to_guess(monkeypatch):
    monkeypatch.delenv('SHRAMKO_USB_PORT', raising=False)
    a, b = on_port(2, (1,)), on_port(3, (2, 4))
    monkeypatch.setattr(usb.core, 'find', lambda **kw: [a, b])
    with pytest.raises(usbnet.UsbNetError) as caught:
        usbnet.find_goggles()
    assert caught.value.errno == errno.EINVAL
    text = str(caught.value)
    assert 'bus 2 port 1' in text and 'bus 3 port 2.4' in text, text


def test_a_named_port_picks_that_device(monkeypatch):
    monkeypatch.delenv('SHRAMKO_USB_PORT', raising=False)
    a, b = on_port(2, (1,)), on_port(3, (2, 4))
    monkeypatch.setattr(usb.core, 'find', lambda **kw: [a, b])
    assert usbnet.find_goggles(port='bus 3 port 2.4') is b
    assert usbnet.find_goggles(port='2:1') is a


def test_a_port_that_no_longer_holds_the_goggles_says_so(monkeypatch):
    monkeypatch.delenv('SHRAMKO_USB_PORT', raising=False)
    a, b = on_port(2, (1,)), on_port(3, (2, 4))
    monkeypatch.setattr(usb.core, 'find', lambda **kw: [a, b])
    with pytest.raises(usbnet.UsbNetError) as caught:
        usbnet.find_goggles(port='bus 9 port 1')
    assert caught.value.errno == errno.ENODEV
    text = str(caught.value)
    assert 'bus 9 port 1' in text and 'bus 2 port 1' in text and 'bus 3 port 2.4' in text, text


def test_a_stale_pin_on_a_lone_device_is_not_taken_silently(monkeypatch):   # pin beats "there is only one"
    monkeypatch.delenv('SHRAMKO_USB_PORT', raising=False)
    a = on_port(2, (1,))
    monkeypatch.setattr(usb.core, 'find', lambda **kw: [a])
    with pytest.raises(usbnet.UsbNetError) as caught:
        usbnet.find_goggles(port='bus 3 port 1')
    assert caught.value.errno == errno.ENODEV
    assert 'bus 3 port 1' in str(caught.value) and 'bus 2 port 1' in str(caught.value), str(caught.value)


def test_the_link_takes_the_port_to_the_finder(usb_calls, monkeypatch):  # noqa: F811
    monkeypatch.delenv('SHRAMKO_USB_PORT', raising=False)
    a, b = on_port(2, (1,)), on_port(3, (2, 4))
    monkeypatch.setattr(usb.core, 'find', lambda **kw: [a, b])
    link = usbnet.UsbRndisLink(port='bus 3 port 2.4', control_timeout=2.0).open()
    try:
        assert [c[0] for c in b.commands] == ['initialize', 'query', 'set']
        assert a.commands == [] and a.claimed == []
    finally:
        link.close()


def test_the_socket_takes_the_port_too(usb_calls, monkeypatch):  # noqa: F811
    monkeypatch.delenv('SHRAMKO_USB_PORT', raising=False)
    a, b = on_port(2, (1,)), on_port(3, (2, 4))
    monkeypatch.setattr(usb.core, 'find', lambda **kw: [a, b])
    sock = usbnet.open_usb_udp_socket(12346, port='bus 2 port 1', control_timeout=2.0)
    try:
        assert sock.host.link._dev is a
        assert b.claimed == []
    finally:
        sock.close()


def test_the_env_pins_the_port_and_the_argument_wins(monkeypatch):
    a, b = on_port(2, (1,)), on_port(3, (2, 4))
    monkeypatch.setattr(usb.core, 'find', lambda **kw: [a, b])
    monkeypatch.setenv('SHRAMKO_USB_PORT', 'bus 2 port 1')
    assert usbnet.find_goggles() is a
    assert usbnet.find_goggles(port='bus 3 port 2.4') is b    # the caller's word outweighs the environment
    monkeypatch.setenv('SHRAMKO_USB_PORT', '   ')             # blank is as unset
    assert usbnet.find_goggles(port=(3, [2, 4])) is b
    monkeypatch.delenv('SHRAMKO_USB_PORT')
    with pytest.raises(usbnet.UsbNetError):
        usbnet.find_goggles()                                 # and back to refusing the two


def test_an_empty_port_is_refused_and_does_not_fall_back_to_the_env(monkeypatch):   # '' is a caller's mistake
    a = on_port(2, (1,))
    monkeypatch.setattr(usb.core, 'find', lambda **kw: [a])
    monkeypatch.setenv('SHRAMKO_USB_PORT', 'bus 2 port 1')
    with pytest.raises(usbnet.UsbNetError) as caught:
        usbnet.find_goggles(port='')
    assert caught.value.errno == errno.EINVAL


def test_a_port_that_is_not_a_port_is_refused(monkeypatch):
    monkeypatch.delenv('SHRAMKO_USB_PORT', raising=False)
    monkeypatch.setattr(usb.core, 'find', lambda **kw: [on_port(2, (1,))])
    for bad in ('3.1.4', '3-1.4', 'bus 3 port', 'bus three port 1', 'abc', 'port 1.4', '3:', 7,
                (3, 5), ('a', (1,)), (3, ('x',))):       # pair-shaped junk: 'not a port' too, never a raw TypeError
        with pytest.raises(usbnet.UsbNetError) as caught:
            usbnet.find_goggles(port=bad)
        assert caught.value.errno == errno.EINVAL, bad
        assert 'bus 3 port 1.4' in str(caught.value), bad    # the message shows the form it wanted


def test_the_port_text_and_reading_of_a_device(monkeypatch):
    monkeypatch.delenv('SHRAMKO_USB_PORT', raising=False)
    assert usbnet.format_usb_port(3, (1, 4)) == 'bus 3 port 1.4'      # the form our libusb implementation shows
    assert usbnet.parse_usb_port('bus 3 port 1.4') == (3, (1, 4))
    assert usbnet.parse_usb_port(' 3:1.4 ') == (3, (1, 4)) == usbnet.parse_usb_port('3/1.4')
    assert usbnet.parse_usb_port((2, [1])) == (2, (1,))
    assert usbnet._device_port(on_port(3, (2, 4))) == (3, (2, 4))
    assert usbnet._device_port(FakeGoggles()) is None                 # a pyusb that cannot report positions


def test_devices_a_pyusb_cannot_place(monkeypatch):
    monkeypatch.delenv('SHRAMKO_USB_PORT', raising=False)
    solo = FakeGoggles()                                    # no bus/port_numbers: an older pyusb
    monkeypatch.setattr(usb.core, 'find', lambda **kw: [solo])
    assert usbnet.find_goggles() is solo                    # one device: still the goggles, no port needed
    monkeypatch.setattr(usb.core, 'find', lambda **kw: [solo, FakeGoggles()])
    with pytest.raises(usbnet.UsbNetError) as caught:       # two: refused, and it says it cannot place them
        usbnet.find_goggles()
    assert 'position unknown' in str(caught.value)
    with pytest.raises(usbnet.UsbNetError) as caught:       # and a pin cannot be honoured without positions
        usbnet.find_goggles(port='bus 2 port 1')
    assert 'bus 2 port 1' in str(caught.value) and 'position unknown' in str(caught.value)


def test_the_refusal_types_tell_a_real_ambiguity_from_a_port_choice(monkeypatch):
    """#437: callers classify a refusal by the exception's own type, never by its errno or its message text (a
    malformed port shares EINVAL with a real ambiguity, an absent device shares ENODEV with a stale choice). Every
    errno stays what it was for callers that read it."""
    monkeypatch.delenv('SHRAMKO_USB_PORT', raising=False)
    a, b = on_port(2, (1,)), on_port(3, (2, 4))
    monkeypatch.setattr(usb.core, 'find', lambda **kw: [a, b])
    with pytest.raises(usbnet.AmbiguousUsbDevices) as caught:   # a real ambiguity: its own type, EINVAL kept
        usbnet.find_goggles()
    assert caught.value.errno == errno.EINVAL
    assert isinstance(caught.value, usbnet.UsbNetError)
    with pytest.raises(usbnet.PortChoiceError) as caught:       # a malformed choice: tested apart from a stale one
        usbnet.find_goggles(port='abc')
    assert caught.value.errno == errno.EINVAL
    assert not isinstance(caught.value, usbnet.AmbiguousUsbDevices)
    monkeypatch.setattr(usb.core, 'find', lambda **kw: [a])
    with pytest.raises(usbnet.PortChoiceError) as caught:       # a stale choice: ENODEV, still no ambiguity
        usbnet.find_goggles(port='bus 9 port 1')
    assert caught.value.errno == errno.ENODEV
    assert not isinstance(caught.value, usbnet.AmbiguousUsbDevices)
    monkeypatch.setattr(usb.core, 'find', lambda **kw: [])
    with pytest.raises(usbnet.UsbNetError) as caught:           # an empty bus: neither subtype (stays plain)
        usbnet.find_goggles()
    assert caught.value.errno == errno.ENODEV
    assert not isinstance(caught.value, (usbnet.AmbiguousUsbDevices, usbnet.PortChoiceError))
