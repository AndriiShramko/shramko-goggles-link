"""Validate the native producer and sender lifecycle over an OS socket pair."""
import io
from pathlib import Path
import socket
import sys
import threading
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'eyepiece-pc'))
import eyepiece_pc as sender
import ep_protocol as ep


class SocketPairClient:
    def __init__(self, sock):
        self.sock = sock

    def setsockopt(self, *_):
        pass

    def __getattr__(self, name):
        return getattr(self.sock, name)


class NativeBackendTests(unittest.TestCase):
    def args(self, *options):
        with patch.dict(sender.os.environ, clear=True):
            args = sender.parse_args(['--source', 'test', '--frames', '2',
                                      '--opentrack-port', '0', '--quiet', *options])
        args.on_picture = Mock()
        return args

    def test_native_selection_does_not_probe_ffmpeg(self):
        args = self.args('--macos-helper', sys.executable, '--fps', '100')
        with patch.object(sender.sys, 'platform', 'darwin'), \
             patch.object(sender, 'find_ffmpeg') as ffmpeg, \
             patch.object(sender, 'session', return_value=dict(reason='ended', sent=2, shown=2)) as session:
            self.assertEqual(sender.run(args, log=Mock())['sent'], 2)
        ffmpeg.assert_not_called()
        session.assert_called_once_with(args, None, 'test pattern', sender.NATIVE_ENCODER, 100)

    def test_legacy_selection_and_command(self):
        args = self.args('--encoder', 'libx264')
        self.assertIsNone(sender.native_capture(args))
        command = sender.producer_command(args, 'ffmpeg', 'test', 'libx264', 60)
        self.assertEqual(command, sender.encoder_command('ffmpeg', 'test', 60, 40, 0, 1,
                                                         frames=2, encoder='libx264', capture='test'))

    def test_invalid_configurations_fail_before_connection(self):
        for options in (('--fps', '90'), ('--zoom', '2'), ('--encoder', 'libx264'),
                        ('--macos-window', 'Simulator'), ('--mbit', '101')):
            with self.subTest(options=options), patch.object(sender.sys, 'platform', 'darwin'):
                args = self.args('--macos-helper', sys.executable, *options)
                with self.assertRaises(sender.StreamError), patch.object(sender.socket, 'create_connection') as connection:
                    sender.run(args)
                connection.assert_not_called()
        with patch.object(sender.sys, 'platform', 'win32'):
            with self.assertRaisesRegex(sender.StreamError, 'requires macOS'):
                sender.native_capture(self.args('--macos-helper', sys.executable))

    def test_window_selection_is_an_argument(self):
        args = self.args('--source', 'desktop', '--macos-window', 'Simulator Window',
                         '--macos-helper', sys.executable)
        with patch.object(sender.sys, 'platform', 'darwin'):
            self.assertEqual(sender.native_capture(args), 'ScreenCaptureKit window')
        self.assertEqual(sender.producer_command(args, None, 'window', sender.NATIVE_ENCODER, 60)[-1],
                         'Simulator Window')

    def exchange(self, *, stop=False, exit_code=0, decoder=2):
        client, peer = socket.socketpair()
        with client, peer:
            peer.settimeout(4)
            messages = []
            errors = []

            def receive():
                info = ep._INFO.pack(ep.EP_VERSION, 1920, 1080, decoder, 0, 0)
                peer.sendall(ep.header(ep.EP_INFO, len(info)) + info)
                parser = ep.Reader()
                try:
                    while data := peer.recv(4096):
                        for kind, flags, body in parser.feed(data):
                            messages.append((kind, flags, body))
                            if kind == ep.EP_VIDEO:
                                frame = ep._FRAME.pack(0, 0, 0, 0, 0, 0, 0)
                                peer.sendall(ep.header(ep.EP_FRAME, len(frame)) + frame)
                    peer.shutdown(socket.SHUT_WR)
                except OSError as error:
                    errors.append(error)

            thread = threading.Thread(target=receive, daemon=True)
            thread.start()
            args = self.args('--macos-helper', sys.executable, '--require-eyepiece-info')
            encoder = Mock()
            aud = b'\0\0\0\1\x09\xf0'
            encoder.stdout = io.BytesIO(aud + b'\0\0\0\1\x65\x88' + aud + b'\0\0\0\1\x41\x88')
            encoder.wait.return_value = exit_code
            encoder.poll.return_value = None
            if stop:
                encoder.stdout = Mock()
                encoder.stdout.read.side_effect = KeyboardInterrupt
            result = None
            with patch.object(sender.socket, 'create_connection', return_value=SocketPairClient(client)), \
                 patch.object(sender.subprocess, 'Popen', return_value=encoder) as start, \
                 patch.object(sender.select, 'select', return_value=([encoder.stdout], [], [])):
                if stop:
                    with self.assertRaises(KeyboardInterrupt):
                        sender.session(args, None, 'test', sender.NATIVE_ENCODER, 60)
                elif exit_code or not decoder:
                    with self.assertRaises(sender.StreamError):
                        sender.session(args, None, 'test', sender.NATIVE_ENCODER, 60)
                else:
                    result = sender.session(args, None, 'test', sender.NATIVE_ENCODER, 60)
            thread.join(timeout=5)
            self.assertFalse(thread.is_alive())
            if not (stop or exit_code or not decoder):
                self.assertEqual(errors, [])
            if not decoder:
                start.assert_not_called()
                self.assertEqual(messages, [])
            else:
                encoder.wait.assert_called()
                encoder.kill.assert_called_once()
                self.assertTrue(encoder.stdout.closed or stop)
            return result, messages

    def test_complete_session_and_restart_flush_last_frame(self):
        for _ in range(2):
            result, messages = self.exchange()
            self.assertEqual((result['sent'], result['shown']), (2, 2))
            self.assertEqual([kind for kind, _, _ in messages], [ep.EP_STREAM, ep.EP_VIDEO, ep.EP_VIDEO])
            self.assertEqual(messages[1][1], ep.EP_FLAG_KEY)

    def test_stop_and_helper_failure_cleanup(self):
        self.exchange(stop=True)
        self.exchange(exit_code=7)

    def test_incompatible_info_prevents_start(self):
        self.exchange(decoder=0)

    def test_stop_reaps_a_real_producer_process(self):
        args = self.args('--macos-helper', sys.executable)
        client, peer = socket.socketpair()
        command = [sys.executable, '-u', '-c',
                   "import sys,time; sys.stdout.buffer.write(bytes.fromhex("
                   "'0000000109f00000000165880000000109f0000000014188')); "
                   "sys.stdout.flush(); time.sleep(10)"]
        original = sender.subprocess.Popen
        children = []

        def launch(*args, **kwargs):
            child = original(*args, **kwargs)
            children.append(child)
            return child

        with client, peer, patch.object(sender, 'producer_command', return_value=command), \
             patch.object(sender.socket, 'create_connection', return_value=SocketPairClient(client)), \
             patch.object(sender.subprocess, 'Popen', side_effect=launch), \
             patch.object(sender, 'is_idr', side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                sender.session(args, None, 'test', sender.NATIVE_ENCODER, 60)
        self.assertEqual(len(children), 1)
        self.assertIsNotNone(children[0].poll())
        self.assertTrue(children[0].stdout.closed)

    def test_peer_disconnect_reaps_a_quiet_producer(self):
        args = self.args('--macos-helper', sys.executable)
        client, peer = socket.socketpair()
        command = [sys.executable, '-c', 'import time; time.sleep(10)']
        original = sender.subprocess.Popen
        children = []

        def launch(*args, **kwargs):
            child = original(*args, **kwargs)
            children.append(child)
            peer.close()
            return child

        with client, peer, patch.object(sender, 'producer_command', return_value=command), \
             patch.object(sender.socket, 'create_connection', return_value=SocketPairClient(client)), \
             patch.object(sender.subprocess, 'Popen', side_effect=launch):
            result = sender.session(args, None, 'test', sender.NATIVE_ENCODER, 60)
        self.assertEqual(result['reason'], 'lost')
        self.assertLess(result['seconds'], 3)
        self.assertEqual(len(children), 1)
        self.assertIsNotNone(children[0].poll())
