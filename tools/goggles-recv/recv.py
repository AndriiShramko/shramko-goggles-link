"""Record the DJI Goggles 3 liveview on a Windows PC, over the OTG / RNDIS USB link.

Part of Shramko Goggles Link (AGPL-3.0-or-later).

With the goggles set to *OTG Wired Connection* and *LiveView sharing*, they appear
as a RNDIS network adapter and stream their liveview as H.264 Annex-B over UDP
(the computer is 192.168.60.1, the goggles 192.168.60.2:9003). This tool subscribes
to that stream, reassembles it (see ``live_protocol.py``) and writes the video units
to a file as they complete -- a raw H.264 elementary stream that VLC and ffmpeg
play as-is, with no re-encode.

Before the first run, give the goggles' adapter the address the stream expects
(once, as Administrator; it touches only that adapter):

    powershell -ExecutionPolicy Bypass -File setup-usb.ps1

Then run this with the goggles plugged in:

    python recv.py

It records to a timestamped ``goggles-liveview-<date>.h264`` next to where you run
it and prints the live bitrate. Stop it with Ctrl+C. Use ``--help`` for the rest.

With ``--stream udp://127.0.0.1:5000`` the same units also go, copied as they are, to
the local network as MPEG-TS (``stream_sink.py``, through ffmpeg), so a player, OBS or
another device can watch while the file is written.

What goes to the goggles: two kinds of small UDP packets, the request for the stream
and the acknowledgement of each video unit. No DUML command, no adb, no file.

The session layer is a port of goggle-3-liveview's LiveProtocol.cs / UdpVideoReceiver.cs
(knpuma, MIT); the recording-by-copy idea is the one docs/goggles-to-device/PLAN.md asks
for.
"""
import argparse
import ipaddress
import socket
import sys
import time
from datetime import datetime
from urllib.parse import urlsplit
from pathlib import Path

from live_protocol import LiveProtocol
from stream_sink import FORMAT_NAMES, FORMATS, StreamSink

GOGGLES_HOST = '192.168.60.2'
GOGGLES_PORT = 9003
LOCAL_PORT = 12346
PC_ADDRESS = '192.168.60.1'

#: With no video unit for this long the stream counts as stopped and is asked for again.
STALL_SECONDS = 3.0

#: What a UDP socket reports when the goggles are there but nothing listens on the port
#: yet (LiveView sharing is off, or restarting). Not the end of the session.
_NOT_LISTENING = (ConnectionResetError, ConnectionRefusedError)


def _link_address(host, port):
    """This PC's address on the goggles' own network, or None when it has none.

    connect() on a UDP socket sends nothing, it only asks the routing table which
    address would be used. Anything outside the goggles' /24 means the packets would
    leave through Wi-Fi or Ethernet, not through the goggles' USB cable.
    """
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect((host, port))
        mine, theirs = probe.getsockname()[0], probe.getpeername()[0]
    except OSError:
        return None
    finally:
        probe.close()
    return mine if mine.rsplit('.', 1)[0] == theirs.rsplit('.', 1)[0] else None


def _open_socket(address, host, port, local_port):
    """A UDP socket on this PC's own side of the link, that hears only the goggles."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        # Windows would let a second program share the port and take half of the packets.
        exclusive = getattr(socket, 'SO_EXCLUSIVEADDRUSE', None)
        if exclusive is not None:
            sock.setsockopt(socket.SOL_SOCKET, exclusive, 1)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 2 * 1024 * 1024)
        sock.bind((address, local_port))
        sock.connect((host, port))
        sock.settimeout(0.25)
    except OSError:
        sock.close()
        raise
    return sock


def _pictures(unit):
    """How many H.264 pictures start in these bytes (slices that begin at macroblock 0)."""
    count, at = 0, unit.find(b'\x00\x00\x01')
    while at >= 0:
        if at + 4 < len(unit) and unit[at + 3] & 0x1f in (1, 5) and unit[at + 4] & 0x80:
            count += 1
        at = unit.find(b'\x00\x00\x01', at + 3)
    return count


class _Recorder:
    """The file being written (none with --no-record) and the count of what went into it."""

    def __init__(self, path):
        self.path = Path(path) if path else None
        self.bytes = self.units = self.pictures = 0
        self.dropped = 0        # units that never arrived whole, left out of the file
        self.seconds = 0.0      # time during which video was arriving, stalls left out
        self._last = None
        self._file = None
        if self.path is not None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._file = self.path.open('xb')       # never over an earlier recording

    def write(self, unit, now):
        if self._file is not None:
            self._file.write(unit)
        self.bytes += len(unit)
        self.units += 1
        self.pictures += _pictures(unit)
        if self._last is not None and now - self._last < STALL_SECONDS:
            self.seconds += now - self._last
        self._last = now

    def rate(self):
        """Pictures a second, or None when the recording is too short to tell."""
        if self.pictures < 2 or self.seconds < 1:
            return None
        return (self.pictures - 1) / self.seconds

    def close(self):
        """Close the file; one that got no video is removed."""
        if self._file is None:
            return
        try:
            self._file.close()
        except OSError as error:
            print('Could not finish the file: %s' % error)
        self._file = None
        if not self.units:
            self.path.unlink(missing_ok=True)


def _print_checklist():
    print('Check that the goggles are on *OTG Wired Connection* with *LiveView sharing*,')
    print('that the cable is plugged in, and that setup-usb.ps1 has been run once as')
    print('Administrator (this PC needs %s on the goggles\' adapter).' % PC_ADDRESS)


def _deliver(unit, now, recorder, streams):
    """Give one video unit to the file recorder and to every network stream.

    A file that cannot be written raises OSError, as before. A stream that stops is
    taken out of `streams` with one line; the recording goes on without it.
    """
    recorder.write(unit, now)
    for sink in list(streams):
        try:
            sink.write(unit, now)
        except OSError as error:
            streams.remove(sink)
            print('\nThe stream to %s stopped (%s); the rest goes on without it.'
                  % (sink.url, error))


def _receive(sock, recorder, duration, timeout, streams=()):
    """Ask for the stream and record it until `duration`, an error or Ctrl+C.

    Every unit goes to the recorder and to each sink in `streams` (see _deliver).
    Returns the exit code. A stream that stops is asked for again with a new session,
    the way starting the tool again would.
    """
    streams = list(streams)
    had_streams = bool(streams)
    protocol = LiveProtocol()
    started = last_stats = time.monotonic()
    last_handshake = last_unit = None
    last_bytes = 0
    confirmed = False
    while True:
        now = time.monotonic()
        if duration is not None and now - started >= duration:
            return 0
        if not recorder.units and now - started >= timeout:
            print('\nNo liveview after %d s.' % timeout)
            _print_checklist()
            return 1
        if last_unit is not None and now - last_unit >= STALL_SECONDS:
            print('\nThe picture stopped; asking the goggles for it again ...')
            protocol = LiveProtocol()
            last_handshake = last_unit = None
        if last_unit is None and (last_handshake is None or now - last_handshake >= 1.0):
            try:
                sock.send(protocol.create_handshake())
            except _NOT_LISTENING:
                pass
            except OSError as error:
                print('\nCould not reach the goggles (%s).' % error)
                _print_checklist()
                return 1
            last_handshake = now
        if recorder.units and now - last_stats >= 1.0:
            rate = (recorder.bytes - last_bytes) * 8 / (now - last_stats) / 1e6
            sys.stdout.write('\r  %5.1f Mbit/s | %6.1f MB | %5d pictures | %3d s   '
                             % (rate, recorder.bytes / 1e6, recorder.pictures,
                                int(now - started)))
            sys.stdout.flush()
            last_stats, last_bytes = now, recorder.bytes
        try:
            data = sock.recv(65536)
        except (socket.timeout, *_NOT_LISTENING):
            continue
        except OSError as error:
            print('\nThe link to the goggles ended (%s).' % error)
            return 1
        dropped = protocol.dropped_units
        result = protocol.accept(data)
        recorder.dropped += protocol.dropped_units - dropped
        if result.confirmed and not confirmed:
            confirmed = True
            print('LiveView session confirmed by the goggles.')
        if result.acknowledgement is not None:
            try:
                sock.send(result.acknowledgement)
            except OSError:
                pass
        if result.video is not None:
            last_unit = time.monotonic()
            try:
                _deliver(result.video, last_unit, recorder, streams)
            except OSError as error:
                print('\nCould not write the file (%s); the recording stops here.' % error)
                return 1
            if had_streams and not streams and recorder.path is None:
                print('Nothing is recorded or streamed any more; stopping.')
                return 1


def _close_streams(streams):
    for sink in streams:
        sink.close()


def record_live(host, port, local_port, record_path, duration, timeout, streams=()):
    """Subscribe to the goggles and write the liveview to `record_path`.

    `streams` are sinks that get every unit as well (stream_sink.StreamSink); they are
    closed here, whatever happens. Returns the process exit code. Prints what it is
    doing so a person can follow it without a debugger; the live line is rewritten in
    place with a carriage return.
    """
    address = _link_address(host, port)
    if address is None:
        _close_streams(streams)
        print('This PC is not on the goggles\' network (%s), so nothing was sent.' % host)
        _print_checklist()
        return 1
    try:
        sock = _open_socket(address, host, port, local_port)
    except OSError as error:
        _close_streams(streams)
        print('Could not open UDP port %d on %s: %s' % (local_port, address, error))
        print('Close any other viewer or second copy of this tool, or try --local-port.')
        return 1
    try:
        recorder = _Recorder(record_path)
    except OSError as error:
        sock.close()
        _close_streams(streams)
        print('Could not create the file: %s' % error)
        return 1

    if recorder.path is not None:
        print('Recording the liveview to %s' % recorder.path)
    elif not streams:
        print('Recording is off (--no-record); showing the live bitrate only.')
    for sink in streams:
        print('Streaming the liveview to %s (%s, copied, not re-encoded)'
              % (sink.url, FORMAT_NAMES.get(sink.format, sink.format)))
    print('Listening on this PC port %d, waiting for the goggles at %s:%d ...'
          % (local_port, host, port))
    try:
        code = _receive(sock, recorder, duration, timeout, streams)
    except KeyboardInterrupt:
        print('\nStopped.')
        code = 0
    finally:
        sys.stdout.write('\n')
        sock.close()
        recorder.close()
        _close_streams(streams)

    if not recorder.units:
        print('No picture arrived, so nothing was recorded.')
        return 1
    rate = recorder.rate()
    print('%s %.1f MB: %d pictures%s, %d incomplete units left out.'
          % ('Received' if recorder.path is None else 'Recorded', recorder.bytes / 1e6,
             recorder.pictures, '' if rate is None else ' (about %.1f a second)' % rate,
             recorder.dropped))
    for sink in streams:
        print('Streamed %d units to %s%s.'
              % (sink.units, sink.url, '' if not sink.dropped else
                 ', %d left out because ffmpeg was behind' % sink.dropped))
    if recorder.path is not None:
        print('The file is %s -- VLC plays it as it is. To put it into an MP4 without'
              % recorder.path)
        print('re-encoding (-r is the picture rate measured now; a raw file stores no times):')
        print('    ffmpeg %s-i "%s" -c copy "%s"'
              % ('' if rate is None else '-r %.2f ' % rate, recorder.path,
                 recorder.path.with_suffix('.mp4')))
    return code


def _on_goggles_link(url, host):
    """True when the stream URL names an address on the goggles' own /24 (the USB link).

    The stream is for a player, OBS or another device; the goggles only ever get the
    request and the acknowledgements. Only a written IP address is checked: a name is
    not looked up here.
    """
    try:
        target = ipaddress.ip_address(urlsplit(url).hostname or '')
        link = ipaddress.ip_network('%s/24' % host, strict=False)
    except ValueError:
        return False
    if getattr(target, 'ipv4_mapped', None) is not None:
        target = target.ipv4_mapped
    return target in link


def main(argv=None):
    parser = argparse.ArgumentParser(
        description='Record the DJI Goggles 3 liveview on this PC (OTG / RNDIS USB link).')
    parser.add_argument('--record', metavar='PATH', default=None,
                        help='where to write the raw H.264 stream, a new file '
                             '(default: goggles-liveview-<timestamp>.h264 here)')
    parser.add_argument('--no-record', action='store_true',
                        help='receive and show the bitrate but write no file')
    parser.add_argument('--stream', metavar='URL', default=None,
                        help='also send the picture, copied as it is, to this URL through '
                             'ffmpeg, for example udp://127.0.0.1:5000 (watch it with '
                             'ffplay or VLC); works with or without a file')
    parser.add_argument('--stream-format', choices=FORMATS, default=FORMATS[0],
                        help='the stream\'s container (default: %s)' % FORMATS[0])
    parser.add_argument('--duration', type=float, metavar='SECONDS', default=None,
                        help='stop after this many seconds (default: until Ctrl+C)')
    parser.add_argument('--timeout', type=float, default=30.0, metavar='SECONDS',
                        help='give up if no liveview arrives (default: 30)')
    parser.add_argument('--host', default=GOGGLES_HOST,
                        help='goggles address (default: %s)' % GOGGLES_HOST)
    parser.add_argument('--port', type=int, default=GOGGLES_PORT,
                        help='goggles port (default: %d)' % GOGGLES_PORT)
    parser.add_argument('--local-port', type=int, default=LOCAL_PORT,
                        help='this PC\'s port to listen on (default: %d)' % LOCAL_PORT)
    args = parser.parse_args(argv)

    if args.no_record:
        record_path = None
    elif args.record:
        record_path = args.record
    else:
        stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
        record_path = 'goggles-liveview-%s.h264' % stamp
    streams = []
    if args.stream and _on_goggles_link(args.stream, args.host):
        print('The stream address in %s is on the goggles\' own network (%s); the stream '
              'is for a player or another device, never for the goggles. Nothing was sent.'
              % (args.stream, args.host))
        return 1
    if args.stream:
        try:            # before anything is sent to the goggles
            streams.append(StreamSink(args.stream, args.stream_format))
        except (OSError, ValueError) as error:
            print('Could not start the stream: %s' % error)
            return 1
    return record_live(args.host, args.port, args.local_port, record_path,
                       args.duration, args.timeout, streams)


if __name__ == '__main__':
    sys.exit(main())
