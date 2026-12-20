"""Simulated RNDIS/LiveView device for the PRODUCTION bridge (test harness, offline).

This is the harness-side reconstruction of the ``SIM_SOURCE``: the
module ``split_bridge.py`` (a byte-for-byte copy) loads with ``runpy`` and subclasses.
It stands in for ``gl_usb_bridge.build_usb_stack`` and the device, so the production
bridge loop, the ``LiveProtocol`` reassembly, the real ``UdpLink`` edge, the
bounded unit writer and the JSON event protocol all run unchanged over a deterministic
in-process "goggles" that streams a local fixture as ordered 256-byte datagram parts.
No USB, no libusb, no network, no device: simulation only.

Contract required by ``split_bridge.py`` (all module level, all provided here):

  ``bridge``           the ``gl_usb_bridge`` module, with ``build_usb_stack`` replaced
                       by ``sim_stack`` (``split_bridge`` asserts the replacement);
  ``sim_stack(...)``   same signature/returns as ``build_usb_stack``:
                       ``(session, link, protocol, handler_box, transport, lib)``;
  ``RealtimeSession``  the session class ``split_bridge`` subclasses. The subclass uses
                       these attributes directly: ``seq`` (next packet sequence base),
                       ``box`` (the bridge's handler box), ``next_unit`` (units emitted),
                       ``log`` (an open writable text file), and ``close()``;
  ``Datagram(data)``   one received datagram; only ``.payload`` is read;
  ``packet(seq, index, count, part)``
                       the bytes of one LiveView video packet (type 2) carrying ``part``
                       as part ``index`` of ``count`` at sequence ``seq``.

Environment (set by the test that launches the bridge supervisor):

  ``GL_SIM_FIXTURE``   the Annex-B fixture the simulated device streams;
  ``GL_SIM_CTRL``      scratch directory: the simulation's log file lives here
                       (``split_bridge`` itself writes its ``pid`` file there);
  ``CASE``             ``split`` cuts the source mid-picture 25 (between the 25th and
                       26th slice start codes, exactly like the boundary
                       harness); anything else streams the aligned whole fixture;
  ``GL_REPO_ROOT``     repository root (defaults to this file's own tree position).

Device behaviour, in bridge-run order: ``start()`` makes the session ready and the
"device" announces itself with one ARP request, so the real ``UdpLink`` learns the
peer MAC before the bridge's first handshake can be delivered. ``send_frame`` answers
ARP, captures the session id from the bridge's handshake and answers it with the
protocol's type-0 confirmation through the bridge's own handler box; video parts and
acknowledgements flow the same way as on the wire. The video pump belongs to the
``split_bridge`` subclass (one burst of complete units, then paced idling until the
bridge's duration/stop ends the run).
"""
import os
import struct
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get('GL_REPO_ROOT') or HERE.parents[4])
for folder in (ROOT / 'mac-app' / 'backend', ROOT / 'tools' / 'goggles-recv'):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

import gl_usb_bridge as bridge  # noqa: E402  (path set up above)
from udp_link import UdpLink  # noqa: E402
from live_protocol import LiveProtocol  # noqa: E402

#: Link identities, identical to udp_link's constants (the device side of them).
DEVICE_IP = (192, 168, 60, 2)
HOST_IP = (192, 168, 60, 1)
DEVICE_MAC = bytes((0x02, 0x60, 0x2d, 0x65, 0x76, 0x01))   # locally administered

#: The session id the bridge's handshake carried; video packets must use it. Read by
#: ``packet()`` (``split_bridge`` calls it as a plain function).
_SESSION = {'id': 0}


class Datagram:
    """One received datagram; the protocol reads ``.payload``."""

    def __init__(self, payload):
        self.payload = bytes(payload)


def header_xor(data):
    """The LiveView header checksum: the XOR of the first seven bytes."""
    r = 0
    for b in data[:7]:
        r ^= b
    return r


def packet(seq, index, count, part):
    """One LiveView video packet (type 2) carrying ``part``.

    Layout (live_protocol module docstring): 8-byte header, the part index and the
    unit's part count in bytes 17..19, payload from byte 20. Bytes 8..16 are the
    device's codec header on the wire; the session layer never reads them, so the
    simulation keeps them zero.
    """
    total = 20 + len(part)
    body = bytearray(total)
    body[0:2] = struct.pack('<H', total | 0x8000)
    body[2:4] = struct.pack('<H', _SESSION['id'])
    body[4:6] = struct.pack('<H', seq & 0xFFFF)
    body[6] = 2
    body[7] = header_xor(body)
    body[17] = (count & 0x7F) | ((index & 1) << 7)
    body[18] = (index >> 1) & 0xFF
    body[19] = (index >> 9) & 0xFF
    body[20:] = part
    return bytes(body)


def _confirm_packet(session):
    """The minimal type-0 confirmation the protocol accepts for ``session``."""
    body = bytearray(8)
    body[0:2] = struct.pack('<H', 8 | 0x8000)
    body[2:4] = struct.pack('<H', session)
    body[7] = header_xor(body)
    return bytes(body)


def _ethernet(ethertype, body, destination=b'\xff' * 6):
    return destination + DEVICE_MAC + struct.pack('!H', ethertype) + body


def _arp(operation, sender_ip, target_ip, target_mac=bytes(6), destination=b'\xff' * 6):
    body = struct.pack('!HHBBH', 1, 0x0800, 6, 4, operation)
    body += DEVICE_MAC + bytes(sender_ip) + target_mac + bytes(target_ip)
    return _ethernet(0x0806, body, destination)


class RealtimeSession:
    """The simulated RNDIS session: always ready, never fails, no real transport.

    ``split_bridge.SplitSession`` overrides ``pump`` (the video burst) and ``close``
    (closing its log); everything the production bridge touches otherwise lives here.
    """

    def __init__(self, *, on_frame, log):
        self._on_frame = on_frame          # the stack's inbound-frame callback
        self.box = None                    # the bridge's handler box (set by sim_stack)
        self.log = log
        self.seq = 0
        self.next_unit = 0
        self.is_ready = False
        self.failure = None
        self.negotiated = 'simulated RNDIS (harness)'
        self.handshakes = 0
        self.acks = 0

    def start(self):
        self.is_ready = True
        # The device announces itself so the real UdpLink learns its MAC address
        # before the bridge's first handshake is sent (otherwise that handshake is
        # dropped pending ARP, exactly like on the wire).
        self._on_frame(_arp(1, DEVICE_IP, HOST_IP), time.monotonic())

    def pump(self, timeout=0.05):
        # The video pump belongs to the split_bridge subclass; the base session has
        # nothing to do but let the bridge's loop turn.
        time.sleep(min(timeout, 0.005))

    def send_frame(self, frame):
        """One Ethernet frame the host side sent (ARP, handshake, acknowledgements)."""
        frame = bytes(frame)
        if len(frame) < 14:
            return
        ethertype = struct.unpack('!H', frame[12:14])[0]
        if ethertype == 0x0806:
            operation = struct.unpack('!H', frame[20:22])[0]
            if operation == 1:
                # The host asks for the device's MAC: answer it.
                self._on_frame(_arp(2, DEVICE_IP, HOST_IP,
                                    target_mac=frame[6:12], destination=frame[6:12]),
                               time.monotonic())
            return
        if ethertype != 0x0800:
            return
        ihl = (frame[14] & 0x0F) * 4
        if frame[23] != 17:                     # not UDP
            return
        udp = frame[14 + ihl:]
        if len(udp) < 8:
            return
        udp_length = struct.unpack('!H', udp[4:6])[0]
        payload = udp[8:max(8, udp_length)]
        if len(payload) == 48 and payload[6] == 0:
            # The LiveView handshake: capture the session id, confirm it through the
            # bridge's own handler box (the protocol's type-0 packet).
            self.handshakes += 1
            _SESSION['id'] = struct.unpack('<H', payload[2:4])[0]
            if self.box is not None:
                self.box[0](Datagram(_confirm_packet(_SESSION['id'])))
        elif len(payload) >= 8 and payload[6] == 4:
            self.acks += 1                      # an acknowledgement: nothing to do

    def close(self):
        pass


class _Lib:
    """Stands in for the libusb context: only ``close()`` is ever called."""

    def closed(self):
        return False

    def close(self):
        pass


def sim_stack(bus, port_path, libusb_path, events, raw_bulk_path=None):
    """The ``build_usb_stack`` replacement: the real link/protocol over the sim device."""
    if raw_bulk_path:
        raise ValueError('the simulated stack has no raw bulk source')
    ctrl = Path(os.environ['GL_SIM_CTRL'])
    session_box = [lambda datagram: None]
    session = RealtimeSession(on_frame=None, log=open(ctrl / 'sim.log', 'w'))

    def to_link(frame, arrival):
        link.handle_frame(frame, arrival)

    session._on_frame = to_link
    link = UdpLink(transmit=session.send_frame,
                   on_datagram=lambda datagram: session_box[0](datagram),
                   log=lambda text: events.log(text))
    session.box = session_box
    protocol = LiveProtocol()
    return session, link, protocol, session_box, None, _Lib()


# split_bridge.py asserts this replacement before it runs the production main().
bridge.build_usb_stack = sim_stack
