"""Record the DJI Goggles 3 liveview on a Windows PC, over the OTG / RNDIS USB link.

Part of Shramko Goggles Link (AGPL-3.0-or-later).

With the goggles set to *OTG Wired Connection* and *LiveView sharing*, they appear
as a RNDIS network adapter and stream their liveview as H.264 Annex-B over UDP
(the computer is 192.168.60.1, the goggles 192.168.60.2:9003). This tool subscribes
to that stream, reassembles it (see ``live_protocol.py``) and writes the bytes it
receives, in order, to a file -- a raw H.264 elementary stream that VLC and ffmpeg
play as-is, with no re-encode and nothing to overheat.

Before the first run, give the goggles' adapter the address the stream expects
(once, as Administrator; it touches only that adapter):

    powershell -ExecutionPolicy Bypass -File setup-usb.ps1

Then run this with the goggles plugged in:

    python recv.py

It records to a timestamped ``goggles-liveview-<date>.h264`` next to where you run
it and prints the live bitrate. Stop it with Ctrl+C. Use ``--help`` for the rest.

The session layer is a port of goggle-3-liveview's LiveProtocol.cs / UdpVideoReceiver.cs
(knpuma, MIT); the recording-by-copy idea is the one docs/goggles-to-device/PLAN.md asks
for. Nothing here writes to the goggles.
"""
import argparse
import socket
import sys
import time
from datetime import datetime
from pathlib import Path

from live_protocol import LiveProtocol

GOGGLES_HOST = '192.168.60.2'
GOGGLES_PORT = 9003
LOCAL_PORT = 12346
PC_ADDRESS = '192.168.60.1'


def _pc_has_address(address):
    """True when this PC already holds `address` on one of its interfaces."""
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.bind((address, 0))
        return True
    except OSError:
        return False
    finally:
        probe.close()


def _open_recorder(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    return path, path.open('wb')


def record_live(host, port, local_port, record_path, duration, timeout):
    """Subscribe to the goggles and write the liveview to `record_path`.

    Returns the process exit code. Prints what it is doing so a person can follow it
    without a debugger; the live line is rewritten in place with a carriage return.
    """
    protocol = LiveProtocol()
    handshake = protocol.create_handshake()

    if not _pc_has_address(PC_ADDRESS):
        print('Note: this PC does not have %s yet.' % PC_ADDRESS)
        print('      Run setup-usb.ps1 once, as Administrator, so the goggles\'')
        print('      adapter gets that address. Continuing anyway...\n')

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 2 * 1024 * 1024)
        sock.bind(('0.0.0.0', local_port))
        sock.connect((host, port))
    except OSError as error:
        sock.close()
        print('Could not open the UDP socket: %s' % error)
        if error.errno == 10048:
            print('Port %d is already in use; try --local-port with another one.' % local_port)
        return 1

    path, out = _open_recorder(record_path) if record_path else (None, None)
    if path is not None:
        print('Recording the liveview to %s' % path)
    else:
        print('Recording is off (--no-record); showing the live bitrate only.')
    print('Listening on this PC port %d, waiting for the goggles at %s:%d ...'
          % (local_port, host, port))

    started = time.monotonic()
    last_handshake = -1.0
    last_stats = started
    last_bytes = 0
    units = 0
    confirmed = False
    try:
        while True:
            now = time.monotonic()
            if duration is not None and now - started >= duration:
                break
            if not units and now - last_handshake >= 1.0:
                try:
                    sock.send(handshake)
                except OSError as error:
                    print('\nCould not reach the goggles (%s).' % error)
                    print('Check that they are on *OTG Wired Connection* with *LiveView')
                    print('sharing*, that the cable is plugged in, and that setup-usb.ps1')
                    print('has been run (this PC needs %s on the goggles\' adapter).'
                          % PC_ADDRESS)
                    return 1
                last_handshake = now
            sock.settimeout(0.25)
            try:
                data, _peer = sock.recvfrom(65536)
            except socket.timeout:
                if not units and now - started >= timeout:
                    print('\nNo liveview after %d s. Check that the goggles are on'
                          % timeout)
                    print('*OTG Wired Connection* with *LiveView sharing*, that the cable')
                    print('is plugged in, and that setup-usb.ps1 has been run.')
                    return 1
                continue
            except OSError as error:
                print('\nSocket error: %s' % error)
                return 1
            result = protocol.accept(data)
            if result.confirmed and not confirmed:
                confirmed = True
                print('LiveView session confirmed by the goggles.')
            if result.acknowledgement is not None:
                try:
                    sock.send(result.acknowledgement)
                except OSError:
                    pass
            if result.video is not None:
                if out is not None:
                    out.write(result.video)
                units += 1
            if now - last_stats >= 1.0:
                rate = (protocol.video_bytes - last_bytes) * 8 / (now - last_stats) / 1e6
                sys.stdout.write('\r  %5.1f Mbit/s | %6.1f MB | %5d units | %3d s   '
                                 % (rate, protocol.video_bytes / 1e6, units,
                                    int(now - started)))
                sys.stdout.flush()
                last_stats = now
                last_bytes = protocol.video_bytes
    except KeyboardInterrupt:
        print('\nStopped.')
    finally:
        sys.stdout.write('\n')
        if out is not None:
            out.close()
        sock.close()

    seconds = max(time.monotonic() - started, 0.001)
    print('Recorded %.1f MB in %.0f s (%d units), about %.1f Mbit/s.'
          % (protocol.video_bytes / 1e6, seconds, units,
             protocol.video_bytes * 8 / seconds / 1e6))
    if path is not None:
        print('The file is %s -- play it with VLC, or remux it without re-encoding:' % path)
        print('    ffmpeg -i "%s" -c copy out.mp4' % path)
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        description='Record the DJI Goggles 3 liveview on this PC (OTG / RNDIS USB link).')
    parser.add_argument('--record', metavar='PATH', default=None,
                        help='where to write the raw H.264 stream '
                             '(default: goggles-liveview-<timestamp>.h264 here)')
    parser.add_argument('--no-record', action='store_true',
                        help='receive and show the bitrate but write no file')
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
    return record_live(args.host, args.port, args.local_port, record_path,
                       args.duration, args.timeout)


if __name__ == '__main__':
    sys.exit(main())