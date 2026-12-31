"""Goggles -> Mac: gl_receive.py against pretend goggles behind a fake USB link (what usbnet.open_usb_udp_socket
gives on a Mac). The units reach the app framed and unchanged, the status lines carry the measured numbers, a slow
app never holds up the receiver, recording is a copy, and a running sender blocks receiving. No USB, no goggles."""
import hashlib
import importlib
import io
import json
import os
import queue
import re
import socket
import struct
import sys
import tempfile
import threading
import time
import types
import unittest
from collections import deque
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(REPO))

import gl_events  # noqa: E402
import gl_receive  # noqa: E402
import gl_session  # noqa: E402
from gui.recv import h264, share_switch  # noqa: E402
from gui.recv import usbnet  # noqa: E402
from gui.recv.live_protocol import LiveProtocol  # noqa: E402
from gui.recv.session import ReceiveSession  # noqa: E402
from gui.recv.source import RELAY_REMOTE, AdbLiveSource, ServiceGoggles, UdpLiveSource  # noqa: E402

PART = 1200
START = b'\x00\x00\x00\x01'


def _emulation_prevented(raw):
    out, zeros = bytearray(), 0
    for b in raw:
        if zeros >= 2 and b <= 3:
            out.append(3)
            zeros = 0
        out.append(b)
        zeros = zeros + 1 if b == 0 else 0
    return bytes(out)


def sps_1920x1080():
    """A baseline SPS of a 1920x1080 picture (120 x 68 macroblocks, 8 rows cropped)."""
    bits = []

    def u(n, v):
        bits.extend((v >> (n - 1 - i)) & 1 for i in range(n))

    def ue(v):
        v += 1
        u(2 * v.bit_length() - 1, v)

    u(8, 66), u(8, 0), u(8, 40)
    ue(0), ue(0), ue(2), ue(1), u(1, 0)
    ue(119), ue(67)
    u(1, 1), u(1, 1), u(1, 1)
    ue(0), ue(0), ue(0), ue(4)
    u(1, 0), u(1, 1)
    while len(bits) % 8:
        bits.append(0)
    raw = bytes(int(''.join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8))
    return START + b'\x67' + _emulation_prevented(raw)


def payload(n, size):
    return bytes((n * 7 + i) % 200 + 20 for i in range(size))


def make_units(count=75, key_every=10):
    """A key unit (SPS, PPS, IDR) every `key_every` units, P pictures between; several datagrams each."""
    units = []
    for n in range(count):
        if n % key_every == 0:
            units.append(sps_1920x1080() + START + b'\x68\xce\x38\x80' + START + b'\x65\x88' + payload(n, 3000))
        else:
            units.append(START + b'\x41\x9a' + payload(n, 1500))
    return units


def packets(session, base, unit):
    chunks = [unit[i:i + PART] for i in range(0, len(unit), PART)]
    out = []
    for part, chunk in enumerate(chunks):
        b = bytearray(bytes(20) + chunk)
        struct.pack_into('<HHH', b, 0, len(b) | 0x8000, session, (base + part * 8) & 0xffff)
        b[6] = 2
        b[7] = LiveProtocol.header_xor(b)
        b[17] = len(chunks) | ((part & 1) << 7)
        b[18] = (part >> 1) & 0xff
        b[19] = part >> 9
        out.append(bytes(b))
    return out


class FakeLink:
    """The socket-like USB link with pretend goggles behind it: after the stream request they confirm and send
    `units` at `fps`, each cut into LiveView datagrams, and count the acknowledgements."""

    def __init__(self, units, fps=50.0):
        self.units, self.fps = list(units), fps
        self.requests, self.acks = [], 0
        self.connected = self.timeout = None
        self.closed = False
        self._queue = deque()
        self._session = self._due = None
        self._next = 0

    def connect(self, address):
        self.connected = address

    def settimeout(self, value):
        self.timeout = value

    def send(self, data):
        if len(data) == 48:
            self.requests.append(bytes(data))
            if self._session is None:
                self._session = struct.unpack_from('<H', data, 2)[0]
                confirm = bytearray(8)
                struct.pack_into('<HH', confirm, 0, 8 | 0x8000, self._session)
                confirm[7] = LiveProtocol.header_xor(confirm)
                self._queue.append(bytes(confirm))
                self._due = time.monotonic()
        elif len(data) == 30 and data[6] == 4:
            self.acks += 1
        return len(data)

    def recv(self, size):
        if not self._queue and self._due is not None and self._next < len(self.units):
            wait = self._due - time.monotonic()
            if wait > 0:
                time.sleep(min(wait, self.timeout or 0.25))
            if time.monotonic() >= self._due:
                self._queue.extend(packets(self._session, self._next * 256, self.units[self._next]))
                self._next += 1
                self._due += 1.0 / self.fps
        if self._queue:
            return self._queue.popleft()
        time.sleep(0.01)
        raise socket.timeout('timed out')

    def close(self):
        self.closed = True


class Output(io.RawIOBase):
    """The app's end of stdout: keeps every byte."""

    def __init__(self):
        self.data = bytearray()
        self.lock = threading.Lock()

    def writable(self):
        return True

    def write(self, b):
        with self.lock:
            self.data += b
        return len(b)


def frames(data):
    """The units in the framed stdout bytes."""
    out, at = [], 0
    while at + 4 <= len(data):
        (n,) = struct.unpack_from('>I', data, at)
        out.append(bytes(data[at + 4:at + 4 + n]))
        at += 4 + n
    assert at == len(data), 'a unit was cut off'
    return out


def events_of(stream, kind):
    lines = [json.loads(line) for line in stream.getvalue().splitlines()]
    return [e for e in lines if e['event'] == kind]


class Run:
    """gl_receive.run in a thread against a FakeLink; stop() asks it to end like SIGINT would."""

    def __init__(self, units, folder, record=False, ffmpeg=None):
        self.link = FakeLink(units)
        self.out, self.err = Output(), io.StringIO()
        self.events = gl_events.Emitter(stream=self.err)
        self.controls = gl_receive.Controls()
        if record:
            self.controls.record(True)
        self.args = gl_receive.parse_cli(['--folder', str(folder)])
        self.source = UdpLiveSource(platform='darwin', usb_opener=lambda port: self.link)
        self.code = None
        self._patch = mock.patch('gui.recv.source.link_address', return_value=None)
        self._patch.start()
        self.thread = threading.Thread(target=self._run, args=(ffmpeg,), daemon=True)
        self.thread.start()

    def _run(self, ffmpeg):
        self.code = gl_receive.run(self.args, self.out, self.events, self.source, ffmpeg, self.controls,
                                   tick_s=0.1, stop_wait_s=20)

    def wait_until_sent(self, timeout=15):
        end = time.monotonic() + timeout
        while self.link._next < len(self.link.units) and time.monotonic() < end:
            time.sleep(0.05)
        time.sleep(0.3)

    def stop(self):
        self.controls.request_stop()
        self.thread.join(30)
        self._patch.stop()
        assert not self.thread.is_alive()


class Receiving(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_units_reach_the_app_framed_and_unchanged(self):
        units = make_units()
        run = Run(units, self.tmp.name)
        run.wait_until_sent()
        run.stop()
        self.assertEqual(run.code, gl_receive.EXIT_OK)
        self.assertEqual(frames(run.out.data), units)            # every unit, in order, byte for byte
        self.assertEqual(run.link.connected, ('192.168.60.2', 9003))
        self.assertTrue(run.link.requests)                       # the stream request went to the goggles
        self.assertEqual(run.link.acks, len(units))              # one acknowledgement per unit
        self.assertTrue(run.link.closed)
        final = events_of(run.err, 'receive')[-1]
        self.assertEqual(final['phase'], 'idle')

    def test_status_lines_show_the_measured_size_fps_and_mbps(self):
        run = Run(make_units(), self.tmp.name)
        run.wait_until_sent()
        run.stop()
        live = [e for e in events_of(run.err, 'receive') if e['phase'] == 'live' and e['fps']]
        self.assertTrue(live, 'no live status line with a rate')
        last = live[-1]
        self.assertEqual((last['width'], last['height']), (1920, 1080))
        self.assertGreater(last['fps'], 30)
        self.assertLess(last['fps'], 70)
        self.assertGreater(last['mbps'], 0.3)
        self.assertEqual(last['via'], 'usb')
        self.assertEqual(last['message'], 'live')
        self.assertFalse(last['recording'])

    def test_recording_is_a_copy_of_the_stream(self):
        units = make_units()
        run = Run(units, self.tmp.name, record=True, ffmpeg=None)
        run.wait_until_sent()
        run.stop()
        final = events_of(run.err, 'receive')[-1]
        self.assertEqual(final['message'], 'saved')
        path = Path(final['record_file'])
        self.assertEqual(path.parent, Path(self.tmp.name))
        self.assertEqual(path.suffix, '.h264')                   # no ffmpeg: the raw stream stays, never re-encoded
        data = path.read_bytes()
        self.assertTrue(h264.has_sps(data[:200]))                # starts where a player can start
        self.assertIn(data, b''.join(units))                     # the same bytes the goggles sent
        self.assertGreater(len(data), len(b''.join(units)) // 2)


class SlowApp(unittest.TestCase):
    def test_a_slow_app_never_holds_up_the_receiver(self):
        key, p = make_units(2, key_every=2)[0], make_units(2)[1]
        pipe = gl_receive.UnitPipe(io.BytesIO(), depth=2, start=False)    # nobody reads
        t0 = time.monotonic()
        results = [pipe.put(u) for u in (key, p, p, p, key, p)]
        self.assertLess(time.monotonic() - t0, 0.5)              # put never waits
        # full after two: the third is dropped, the next P waits for an SPS, the key unit would fit again only when
        # there is room, so it is dropped too and resync goes on
        self.assertEqual(results, [True, True, False, False, False, False])
        self.assertEqual(pipe.dropped, 4)
        pipe._queue.get_nowait()
        pipe._queue.get_nowait()
        self.assertFalse(pipe.put(p))                            # still waiting for a key unit after the loss
        self.assertTrue(pipe.put(key))
        self.assertTrue(pipe.put(p))


class Setup(unittest.TestCase):
    def test_without_the_core_it_says_where_it_looked(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(OSError) as raised:
                gl_receive.add_core_to_path(tmp)
        self.assertIn('recv', str(raised.exception))

    def test_a_running_sender_blocks_receiving(self):
        err = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(gl_receive.gl_backend, 'prime_libusb'), \
                mock.patch.object(gl_receive, 'take_guard', return_value=None), \
                mock.patch.object(gl_receive, 'run') as run:
            code = gl_receive.main(['--consent-service-mode', '--folder', tmp], events=gl_events.Emitter(stream=err))
        self.assertEqual(code, gl_receive.EXIT_BUSY)
        run.assert_not_called()
        last = events_of(err, 'receive')[-1]
        self.assertEqual((last['phase'], last['message']), ('error', 'busy'))
        self.assertEqual(events_of(err, 'exit')[-1]['code'], gl_receive.EXIT_BUSY)

    def test_the_guard_is_the_senders_guard(self):
        module = types.SimpleNamespace(acquire=mock.Mock(return_value='held'))
        self.assertEqual(gl_receive.take_guard(module, print), 'held')
        module.acquire.assert_called_once_with(log=print)

    def test_command_line(self):
        args = gl_receive.parse_cli([])
        self.assertTrue(args.folder.replace('\\', '/').endswith('Movies/Goggles Link'))
        self.assertFalse(args.record)
        self.assertFalse(args.consent)
        args = gl_receive.parse_cli(['--watch-parent', '--record', '--folder', '/x', '--consent-service-mode'])
        self.assertEqual((args.watch_parent, args.record, args.folder, args.consent), (True, True, '/x', True))


class Consent(unittest.TestCase):
    """The app passes --consent-service-mode only after the user confirmed the tab's dialog; without it the helper
    starts nothing: no core, no guard, no adb, no USB."""

    def start(self, argv):
        err = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(gl_receive.gl_backend, 'add_pydeps_to_path') as pydeps, \
                mock.patch.object(gl_receive.gl_backend, 'prime_libusb'), \
                mock.patch.object(gl_receive, 'take_guard', return_value=None) as guard, \
                mock.patch.object(gl_receive, 'choose_source') as choose, \
                mock.patch.object(gl_receive, 'run') as run:
            code = gl_receive.main(argv + ['--folder', tmp], events=gl_events.Emitter(stream=err))
        return code, err, (pydeps, guard, choose, run)

    def test_without_the_flag_nothing_starts(self):
        for argv in ([], ['--watch-parent'], ['--watch-parent', '--record']):
            code, err, touched = self.start(argv)
            self.assertEqual(code, gl_receive.EXIT_PROBLEM, argv)
            for part in touched:
                part.assert_not_called()
            last = events_of(err, 'receive')[-1]
            self.assertEqual((last['phase'], last['message']), ('error', 'error'))
            self.assertIn('--consent-service-mode', last['detail'])
            self.assertEqual(events_of(err, 'exit')[-1]['code'], gl_receive.EXIT_PROBLEM)

    def test_with_the_flag_it_goes_on_to_the_guard(self):
        code, _err, (pydeps, guard, choose, run) = self.start(['--watch-parent', '--consent-service-mode'])
        self.assertEqual(code, gl_receive.EXIT_BUSY)                  # the fake guard says busy: it got that far
        pydeps.assert_called_once_with()
        guard.assert_called_once()
        choose.assert_not_called()

    def test_the_app_sends_the_same_flag_only_after_its_dialog(self):
        sources = REPO / 'mac-app' / 'app' / 'Sources'
        core = (sources / 'GogglesLinkCore' / 'ReceiveStream.swift').read_text(encoding='utf-8')
        model = (sources / 'GogglesLink' / 'AppModel.swift').read_text(encoding='utf-8')
        tab = (sources / 'GogglesLink' / 'ReceiveTab.swift').read_text(encoding='utf-8')
        self.assertIn('public static let flag = "%s"' % gl_receive.CONSENT_FLAG, core)
        self.assertIn('guard isGiven else { return nil }', core)
        start = model[model.index('func startReceiving()'):]
        start = start[:start.index('receiver.start(command: command)')]
        self.assertIn('let arguments = receiveConsent.arguments(folder: ReceiveModel.folder)', start)
        self.assertNotIn('"--watch-parent"', start)                   # the arguments come from ReceiveConsent only
        self.assertIn('if model.needsReceiveConsent {\n                        showsReceiveConsent = true', tab)
        self.assertIn('Button("Start", action: model.confirmReceiving)', tab)
        joined = re.sub(r'\\\r?\n[ \t]*', '', tab)                    # Swift multi-line literals joined at the "\"
        german = dict(re.findall(r'^"(.*)" = "(.*)";\s*$', (REPO / 'mac-app/app/Resources/de.lproj/'
                                                              'Localizable.strings').read_text(encoding='utf-8'), re.M))
        for text in ('Start receiving from the goggles?',
                     'Start changes three things on the goggles. Service mode: the goggles stay in it until you '
                     'switch them off. The “Share Liveview to Mobile Device via Wi-Fi” tile is switched on; Stop '
                     'switches it back off if this app switched it on. The small program ggl_lvrelay is copied to '
                     '/data/local/tmp on the goggles; Stop deletes it. If the app crashes or the cable is pulled, ggl_lvrelay '
                     'stays on the goggles until the next Start and Stop, or until you delete it; switching the '
                     'goggles off still ends service mode and switches the tile off.'):
            self.assertIn(text, joined)
            self.assertTrue(german.get(text) and german[text] != text, text)


def confirm_datagram(session):
    b = bytearray(8)
    struct.pack_into('<HH', b, 0, 8 | 0x8000, session)
    b[7] = LiveProtocol.header_xor(b)
    return bytes(b)


class FakePipe:
    """The stdout of `adb exec-out` (blocks until a chunk comes; b'' when the process ended)."""

    def __init__(self):
        self.chunks = queue.Queue()

    def read(self, _size):
        return self.chunks.get()

    def close(self):
        pass


class FakeProc:
    def __init__(self):
        self.stdout = FakePipe()

    def terminate(self):
        self.stdout.chunks.put(b'')

    kill = terminate

    def wait(self, timeout=None):
        return 0


class FakeServiceGoggles:
    """What service_finder's `wrap` gives: the goggles in service mode as the relay and the share tile see them.
    test_binder answers like DJI's (tile off after power-on), the relay sends `units` paced at 50 a second."""

    def __init__(self, units, want, tile=0):
        self.units, self.want, self.tile = list(units), want, tile
        self.commands, self.pushed, self.relays = [], [], []
        self.fed = 0
        self._remote = ''

    def shell(self, cmd, timeout=30):
        self.commands.append(cmd)
        if cmd == share_switch.MENU_COMMAND:      # as DJI's test_binder prints it (Goggles 3, 01.00.1600, 18.12.2026)
            return ('            5 : Format storage dev with index   \r\n            8 : Set parameter       \r\n'
                    '            9 : Get parameter       \r\n')
        if cmd == share_switch.READ_COMMAND:
            return 'get param succeed: valInt %d valBool %d\n' % (self.tile, self.tile)
        if cmd in (share_switch.ON_COMMAND, share_switch.OFF_COMMAND):
            self.tile = 1 if cmd == share_switch.ON_COMMAND else 0
            return 'cmd excute succeed\n'
        if cmd.startswith('sha256sum '):
            return '%s  file\n' % self.want if cmd.split()[1].endswith('.tmp') or self._remote else ''
        if cmd.startswith('mv -f '):
            self._remote = self.want
        return ''

    def push(self, local, remote):
        self.pushed.append((local, remote))

    def exec_out(self, cmd):
        proc = FakeProc()
        self.relays.append(cmd)
        if len(self.relays) == 1:       # the first relay sends the picture; one started after a stall sends nothing
            threading.Thread(target=self._feed, args=(proc.stdout.chunks,), daemon=True).start()
        return proc

    def _feed(self, chunks):
        session = 0x1234
        chunks.put(confirm_datagram(session))
        for n, unit in enumerate(self.units):
            time.sleep(0.02)
            chunks.put(b''.join(packets(session, n * 256, unit)))
            self.fed += 1


class FakeAdb:
    """deploy_goggles3.Adb as the finder uses it: find_goggles answers while the goggles are in service mode."""

    def __init__(self, path, service=False):
        self.adb, self.service = path, service

    def find_goggles(self):
        return 'goggles' if self.service else None


class Refused(Exception):
    def __init__(self, code, text):
        super().__init__(text)
        self.code = code


class FakeLinkEnd:
    closed = False

    def close(self):
        self.closed = True


def fake_deps(reach, adb):
    """gl_session.Deps with the parts the way to service mode uses; `reach` stands for service_mode.reach."""
    usb = types.SimpleNamespace(
        Goggles=types.SimpleNamespace(open=lambda: types.SimpleNamespace(links=[FakeLinkEnd()], adb_mode=False)),
        NotConnected=type('NotConnected', (Exception,), {}), UsbBusy=type('UsbBusy', (Exception,), {}),
        NotGoggles3=type('NotGoggles3', (Exception,), {}))
    service_mode = types.SimpleNamespace(reach=reach, Refused=Refused, BusyWait=lambda *a: None)
    deploy = types.SimpleNamespace(Adb=lambda path: adb, find_adb=lambda log=None: adb.adb, ADB_ENV={}, NO_WINDOW=0)
    return gl_session.Deps(goggles_usb=usb, deploy=deploy, eyepiece_pc=None, deadman=None,
                           device_profiles=types.SimpleNamespace(TwoGoggles=type('TwoGoggles', (Exception,), {})),
                           service_mode=service_mode, tinkerglass_guard=None)


class ServiceMode(unittest.TestCase):
    """Start: service mode (reached first from normal mode) -> the adb relay with DJI's share tile switched on by
    the program; anything missing on that way -> RNDIS exactly as before, with one line that says why."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = tmp.name
        self.relay = Path(tmp.name) / 'ggl_lvrelay'
        self.relay.write_bytes(b'relay build for the test')
        self.want = hashlib.sha256(self.relay.read_bytes()).hexdigest()
        self.err = io.StringIO()
        self.events = gl_events.Emitter(stream=self.err)
        self.controls = gl_receive.Controls()
        self.reached = []
        patch = mock.patch.object(share_switch, 'run_log', share_switch.run_log)   # choose_source re-points it
        patch.start()
        self.addCleanup(patch.stop)

    def choose(self, reach, adb, goggles=None, **kw):
        kw.setdefault('relay', str(self.relay))
        kw.setdefault('want', self.want)
        return gl_receive.choose_source(self.events, self.controls, load=lambda: fake_deps(reach, adb),
                                        wrap=lambda pinned: goggles, sleep=lambda s: None, **kw)

    def already(self, adb, wait, say, **kw):
        self.reached.append('already')
        wait()
        say('Already in service mode.')
        return None

    def fallback_lines(self):
        return [e for e in events_of(self.err, 'receive') if e['message'] == 'usb_fallback']

    def test_in_service_mode_the_picture_comes_through_adb_with_the_tile_switched_on(self):
        units = make_units(40)
        adb = FakeAdb('/app/bin/adb', service=True)
        goggles = FakeServiceGoggles(units, self.want, tile=0)
        source = self.choose(self.already, adb, goggles)
        self.assertIsInstance(source, AdbLiveSource)
        self.assertEqual(self.fallback_lines(), [])
        out = Output()
        args = gl_receive.parse_cli(['--folder', self.folder])
        thread = threading.Thread(target=lambda: gl_receive.run(args, out, self.events, source, None, self.controls,
                                                                tick_s=0.1, stop_wait_s=20), daemon=True)
        thread.start()
        end = time.monotonic() + 15
        while goggles.fed < len(units) and time.monotonic() < end:
            time.sleep(0.05)
        time.sleep(0.4)
        self.controls.request_stop()
        thread.join(30)
        self.assertFalse(thread.is_alive())
        self.assertEqual(frames(out.data), units)                     # every unit, in order, byte for byte
        self.assertEqual(goggles.pushed, [(str(self.relay), RELAY_REMOTE + '.tmp')])
        tile = [c for c in goggles.commands if 'test_binder' in c]
        self.assertEqual(tile, [share_switch.MENU_COMMAND, share_switch.READ_COMMAND, share_switch.ON_COMMAND,
                                share_switch.READ_COMMAND, share_switch.MENU_COMMAND,
                                share_switch.OFF_COMMAND])            # on at Start, back off at the end (it was off)
        self.assertEqual(goggles.tile, 0)
        # the core's close() (gui/recv/source.py) deletes the relay from the goggles after the tile went back
        self.assertEqual(goggles.commands[-2:], [share_switch.OFF_COMMAND,
                                                 'rm -f /data/local/tmp/ggl_lvrelay /data/local/tmp/ggl_lvrelay.tmp'])
        live = [e for e in events_of(self.err, 'receive') if e['phase'] == 'live']
        self.assertTrue(live)
        self.assertEqual(live[-1]['via'], 'adb')
        tile_logs = [e['text'] for e in events_of(self.err, 'log') if e['text'].startswith('share tile:')]
        self.assertEqual(tile_logs, ['share tile: switched on by this program (it was off)',
                                     'share tile: switched back off'])

    def test_the_tile_commands_are_exactly_the_fixed_ones(self):
        goggles = FakeServiceGoggles([], self.want, tile=0)
        source = self.choose(self.already, FakeAdb('/app/bin/adb', service=True), goggles)
        self.assertTrue(source.ready())
        source.open()
        source.close()
        tile = [c for c in goggles.commands if 'test_binder' in c]
        self.assertTrue(tile)
        self.assertTrue(set(tile) <= set(share_switch.COMMANDS), tile)
        self.assertEqual(set(tile), set(share_switch.COMMANDS))
        others = [c for c in goggles.commands if c not in share_switch.COMMANDS]
        self.assertTrue(all(c.split()[0] in ('sha256sum', 'mv', 'chmod', 'rm') for c in others), others)
        self.assertEqual([c for c in others if c.startswith('rm ')],
                         ['rm -f /data/local/tmp/ggl_lvrelay /data/local/tmp/ggl_lvrelay.tmp'])

    def test_normal_mode_is_switched_to_service_mode_first_then_adb(self):
        adb = FakeAdb('/app/bin/adb', service=False)
        opened = []

        def enable(adb_, wait, say, on_state, on_device, sleep, clock, usb, guard, on_silent=None):
            opened.append(wait())
            on_device({'model': 'DJI Goggles 3', 'firmware': '01.00.16.00'})
            on_state('enabling_service')
            say('Enabling temporary service mode (undone by rebooting the goggles)...')
            on_state('waiting_adb')
            adb.service = True
            self.reached.append('enabled')
            return {'model': 'DJI Goggles 3'}

        goggles = FakeServiceGoggles([], self.want)
        source = self.choose(enable, adb, goggles)
        self.assertEqual(self.reached, ['enabled'])
        self.assertIsInstance(source, AdbLiveSource)
        self.assertTrue(source.ready())                               # adb finds them after the switch
        states = [(e['phase'], e['message']) for e in events_of(self.err, 'receive')]
        self.assertEqual(states, [('preparing', 'enabling_service'), ('preparing', 'waiting_adb')])
        self.assertIn('service mode', events_of(self.err, 'receive')[-1]['detail'])
        self.assertTrue(opened[0].links[0].closed)                    # the DUML link is not left open
        self.assertEqual(self.fallback_lines(), [])

    def test_service_mode_not_reached_falls_back_to_rndis(self):
        def refuse(*a, **k):
            raise Refused('service_mode_failed', 'The goggles did not switch to service mode.')

        source = self.choose(refuse, FakeAdb('/app/bin/adb'), udp=lambda: 'rndis')
        self.assertEqual(source, 'rndis')
        lines = self.fallback_lines()
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0]['phase'], 'preparing')
        self.assertIn('did not switch to service mode', lines[0]['detail'])

    def test_the_way_to_service_mode_has_a_time_limit(self):
        now = [0.0]

        def forever(adb, wait, say, on_state, on_device, sleep, clock, usb, guard, on_silent=None):
            while True:                                               # goggles that stay silent
                sleep(2)
                now[0] += 2

        source = self.choose(forever, FakeAdb('/app/bin/adb'), udp=lambda: 'rndis', limit_s=10, clock=lambda: now[0])
        self.assertEqual(source, 'rndis')
        self.assertLessEqual(now[0], 12)
        self.assertIn('not reached within 10 s', self.fallback_lines()[0]['detail'])

    def silent_goggles(self, now, answer_after=None):
        """service_mode.reach's own silent branch, on a fake clock: on USB, no answer; on_silent at SILENT_HINT_S;
        with answer_after the goggles answer from then on (the next state) and stay in the reach."""
        def reach(adb, wait, say, on_state, on_device, sleep, clock, usb, guard, on_silent=None):
            wait()
            on_state('goggles_silent')
            start, hinted, answers = now[0], False, [answer_after]
            while True:
                quiet = now[0] - start
                if answers[0] is not None and quiet >= answers[0]:
                    on_state('enabling_service')
                    answers[0] = None
                if quiet >= 25 and not hinted:
                    hinted = True
                    on_silent(quiet)
                sleep(2)
                now[0] += 2
        return reach

    def test_goggles_off_is_shown_once_the_reach_is_sure_and_ends_without_the_rndis_path(self):
        # review aba57bae #5: the same detection as the Windows tab's rx_msg_goggles_off (service_mode.reach)
        now = [0.0]
        with self.assertRaises(gl_receive.GogglesOff) as end:
            self.choose(self.silent_goggles(now), FakeAdb('/app/bin/adb'),
                        udp=lambda: self.fail('the RNDIS path for silent goggles'), limit_s=90, clock=lambda: now[0])
        lines = [(e['phase'], e['message']) for e in events_of(self.err, 'receive')]
        self.assertEqual(lines, [('preparing', 'goggles_silent'), ('preparing', 'goggles_off')])
        off = [e for e in events_of(self.err, 'receive') if e['message'] == 'goggles_off'][0]
        self.assertIn('silent for 26 s', off['detail'])                 # the moment the reach was sure, not a guess
        self.assertIn('switched off, only charging; switch them on', str(end.exception))
        self.assertIn('silent for 90 s', str(end.exception))
        self.assertEqual(self.fallback_lines(), [])

    def test_neg_goggles_that_answer_after_the_hint_take_the_rndis_path_as_before(self):
        now = [0.0]
        source = self.choose(self.silent_goggles(now, answer_after=40), FakeAdb('/app/bin/adb'), udp=lambda: 'rndis',
                             limit_s=90, clock=lambda: now[0])
        self.assertEqual(source, 'rndis')
        self.assertIn('not reached within 90 s', self.fallback_lines()[0]['detail'])

    def test_neg_stop_during_goggles_off_is_the_old_stop(self):
        now = [0.0]
        reach = self.silent_goggles(now)

        def stopped(*a, **k):
            threading.Timer(0, self.controls.request_stop).run()
            return reach(*a, **k)
        self.assertEqual(self.choose(stopped, FakeAdb('/app/bin/adb'), udp=lambda: 'rndis', limit_s=90,
                                     clock=lambda: now[0]), 'rndis')
        self.assertEqual(self.fallback_lines(), [])

    def test_main_ends_on_goggles_off_with_that_message(self):
        err = io.StringIO()
        events = gl_events.Emitter(stream=err)
        guard = types.SimpleNamespace(release=lambda: None)

        def off(events_, controls):
            raise gl_receive.GogglesOff(gl_receive.SILENT_TEXT % 90)
        with mock.patch.object(gl_receive.gl_backend, 'prime_libusb'), \
                mock.patch.object(gl_receive, 'take_guard', return_value=guard), \
                mock.patch.object(gl_receive, 'signal', mock.MagicMock()), \
                mock.patch.object(gl_receive, 'choose_source', off), \
                mock.patch.object(gl_receive, 'run', lambda *a, **k: self.fail('a run for goggles that are off')):
            code = gl_receive.main(['--consent-service-mode', '--folder', self.folder], events=events)
        self.assertEqual(code, gl_receive.EXIT_PROBLEM)
        last = events_of(err, 'receive')[-1]
        self.assertEqual((last['phase'], last['message']), ('error', 'goggles_off'))
        self.assertIn('switched off, only charging', last['detail'])

    def test_stop_on_the_way_ends_it_without_a_fallback_line(self):
        def forever(adb, wait, say, on_state, on_device, sleep, clock, usb, guard, on_silent=None):
            self.controls.request_stop()
            while True:
                sleep(2)

        self.assertEqual(self.choose(forever, FakeAdb('/app/bin/adb'), udp=lambda: 'rndis'), 'rndis')
        self.assertEqual(self.fallback_lines(), [])

    def test_a_missing_or_other_relay_falls_back_before_any_goggles_contact(self):
        for relay, want, text in ((str(self.relay) + '.missing', self.want, 'not in this app'),
                                  (str(self.relay), '0' * 64, 'not the pinned build')):
            self.reached.clear()
            source = self.choose(self.already, FakeAdb('/app/bin/adb', service=True), relay=relay, want=want,
                                 udp=lambda: 'rndis')
            self.assertEqual(source, 'rndis')
            self.assertEqual(self.reached, [])                       # service mode never asked for
            self.assertIn(text, self.fallback_lines()[-1]['detail'])

    def test_no_adb_falls_back(self):
        deps = fake_deps(self.already, FakeAdb('/app/bin/adb'))

        def no_adb(log=None):
            raise SystemExit('no adb')

        deps.deploy.find_adb = no_adb
        source = gl_receive.choose_source(self.events, self.controls, load=lambda: deps, relay=str(self.relay),
                                          want=self.want, udp=lambda: 'rndis')
        self.assertEqual(source, 'rndis')
        self.assertIn('no adb', self.fallback_lines()[0]['detail'])

    def test_the_mac_finder_pins_the_goggles_adb_finds(self):
        deploy = types.SimpleNamespace(ADB_ENV={'ADB_MDNS': '0'}, NO_WINDOW=0)
        adb = FakeAdb('/app/bin/adb', service=False)
        find = gl_receive.service_finder(deploy, adb)
        self.assertIsNone(find())
        adb.service = True
        found = find()
        self.assertIsInstance(found, ServiceGoggles)
        self.assertIs(found._adb, adb)

    def test_the_session_sees_the_sources_own_wait_reasons(self):
        tee = gl_receive.tee_source(types.SimpleNamespace(name='adb', dropped=0, stopped_key='share_paused'), None)
        self.assertEqual(tee.stopped_key, 'share_paused')

    def test_waiting_usb_carries_no_log_text_as_detail(self):
        # The tab replaces its cable advice with *any* non-empty detail of a waiting_link line
        # (ReceiveStream.waitingLinkNotice), so the last log text of the way to service mode -- a device line,
        # a guard or busy message -- must not become that detail; only an explicit reason belongs there.
        def reach(adb, wait, say, on_state, on_device, sleep, clock, usb, guard, on_silent=None):
            wait()
            on_device({'model': 'DJI Goggles 3', 'firmware': '01.00.16.00'})   # -> a "device: ..." log line
            say('Service mode: looking for the goggles on USB.')
            on_state('waiting_usb')
            on_state('enabling_service')
            raise Refused('service_mode_failed', 'The goggles did not switch to service mode.')

        self.assertEqual(self.choose(reach, FakeAdb('/app/bin/adb'), udp=lambda: 'rndis'), 'rndis')
        lines = events_of(self.err, 'receive')
        waiting = [e for e in lines if e['phase'] == 'waiting_link']
        self.assertEqual([w['message'] for w in waiting], ['waiting_usb'])
        self.assertEqual(waiting[0]['detail'], '')               # the tab keeps its cable advice
        preparing = [e for e in lines if e['message'] == 'enabling_service'][0]
        self.assertIn('Service mode: looking for the goggles', preparing['detail'])   # preparing: unchanged


def on_port(bus, ports):
    """A stand-in for a pyusb device at a physical position: the finder reads bus/port_numbers and nothing else."""
    return types.SimpleNamespace(bus=bus, port_numbers=tuple(ports))


class WaitingLinkReasons(unittest.TestCase):
    """#437: the waiting-link status lines of the wrapped backend, through the real usbnet enumeration
    against a fake pyusb module (no libusb, no USB, nothing opened). Only a real ambiguity reads as 'several';
    a malformed or stale SHRAMKO_USB_PORT choice stays 'no_adapter' but its reason reaches the app as the line's
    detail; an empty bus keeps the base's empty detail; a recovered route clears both reason fields."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def enumerate_as(self, devices, env_port=None):
        """Point the real gui.recv.usbnet at a fake pyusb whose usb.core.find enumerates `devices`."""
        usb = types.ModuleType('usb')
        core = types.ModuleType('usb.core')
        util = types.ModuleType('usb.util')
        core.NoBackendError = type('NoBackendError', (Exception,), {})
        core.find = lambda **kw: list(devices)
        usb.core, usb.util = core, util
        modules = mock.patch.dict(sys.modules, {'usb': usb, 'usb.core': core, 'usb.util': util})
        modules.start()
        env = mock.patch.dict(os.environ, {} if env_port is None else {'SHRAMKO_USB_PORT': env_port})
        env.start()
        if env_port is None:
            os.environ.pop('SHRAMKO_USB_PORT', None)      # inside patch.dict: restored at the stop below
        self.addCleanup(lambda: (env.stop(), modules.stop(), importlib.reload(usbnet)))
        importlib.reload(usbnet)                          # binds the fake pyusb (a real one is not here)

    def waiting_line(self, devices, env_port=None):
        """One waiting-link `receive` line of a real gl_receive.run (in a thread, as the app starts it)."""
        self.enumerate_as(devices, env_port)
        source = UdpLiveSource(platform='darwin')         # the real _open_usb -> the real usbnet chain
        out, err = Output(), io.StringIO()
        events = gl_events.Emitter(stream=err)
        controls = gl_receive.Controls()
        args = gl_receive.parse_cli(['--folder', self.tmp.name])
        with mock.patch('gui.recv.source.link_address', return_value=None):
            thread = threading.Thread(target=gl_receive.run, daemon=True,
                                      args=(args, out, events, source, None, controls),
                                      kwargs={'tick_s': 0.05, 'stop_wait_s': 20})
            thread.start()
            line, deadline = None, time.monotonic() + 15
            while line is None and time.monotonic() < deadline:
                for raw in err.getvalue().splitlines():
                    try:
                        event = json.loads(raw)
                    except ValueError:
                        continue                          # a line the emitter is still writing
                    if event.get('event') == 'receive' and event.get('phase') == 'waiting_link':
                        line = event
                if line is None:
                    time.sleep(0.05)
            controls.request_stop()
            thread.join(30)
        self.assertIsNotNone(line, 'no waiting-link status line arrived')
        return line, source

    def test_two_matching_devices_read_as_several_with_the_reason(self):
        line, source = self.waiting_line([on_port(3, (1, 4)), on_port(3, (1, 5))])
        self.assertEqual(line['message'], 'several')
        self.assertEqual(source.net, 'several')
        self.assertIn('bus 3 port 1.4', line['detail'])
        self.assertIn('bus 3 port 1.5', line['detail'])
        self.assertIn('SHRAMKO_USB_PORT', line['detail'])
        self.assertFalse(line['detail'].startswith('[Errno'))            # the reason, without the errno prefix
        self.assertTrue(line['usb_problem'].startswith('[Errno 22]'))    # the raw diagnostic keeps it (as the base)

    def test_a_malformed_port_is_no_adapter_with_an_actionable_reason(self):
        line, source = self.waiting_line([], env_port='bad')             # zero devices: the parse fails first
        self.assertEqual(line['message'], 'no_adapter')                  # never 'several' (#437)
        self.assertEqual(source.net, 'no_adapter')
        self.assertIn('Not a USB port', line['detail'])                  # actionable: it shows the wanted form
        self.assertIn("'bad'", line['detail'])
        self.assertFalse(line['detail'].startswith('[Errno'))

    def test_a_stale_port_names_both_positions(self):
        line, _ = self.waiting_line([on_port(3, (1, 4))], env_port='bus 9 port 1')
        self.assertEqual(line['message'], 'no_adapter')                  # a stale choice is not 'several'
        self.assertIn('bus 9 port 1', line['detail'])                    # the choice...
        self.assertIn('bus 3 port 1.4', line['detail'])                  # ...and where the id is now

    def test_an_empty_bus_keeps_the_base_message_and_empty_detail(self):
        line, _ = self.waiting_line([])
        self.assertEqual(line['message'], 'no_adapter')
        self.assertEqual(line['detail'], '')                             # nothing is appended to the message
        self.assertIn('No DJI Goggles 3 network link on USB', line['usb_problem'])   # the diagnostic stays raw

    def test_a_recovered_route_clears_both_reason_fields_including_the_wire_one(self):
        self.enumerate_as([on_port(3, (1, 4)), on_port(3, (1, 5))])
        source = UdpLiveSource(platform='darwin')
        with mock.patch('gui.recv.source.link_address', return_value=None):
            self.assertFalse(source.ready())
        self.assertEqual(source.net, 'several')
        self.assertTrue(source.usb_problem)
        session = ReceiveSession(source, folder=self.tmp.name, net=lambda: source.net or 'no_adapter')
        pipe = types.SimpleNamespace(dropped=0)
        self.assertEqual(gl_receive.status(session, source, pipe)['usb_problem'], source.usb_problem)
        with mock.patch('gui.recv.source.link_address', return_value='192.168.60.1'):   # the OS network is back
            self.assertTrue(source.ready())
        self.assertEqual(source.net, 'ready')
        self.assertEqual(source.usb_problem, '')                         # #437: both fields...
        self.assertEqual(getattr(source, 'usb_notice', '<absent>'), '')  # ...on every ready path
        self.assertEqual(gl_receive.status(session, source, pipe)['usb_problem'], '')    # the raw wire field too


if __name__ == '__main__':
    unittest.main()
