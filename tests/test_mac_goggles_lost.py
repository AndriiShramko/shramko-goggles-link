"""#153 (Zeyphers, 1.6.0 arm64): the Mac run ended with an unhandled `eyepiece_pc.GogglesLost` traceback
("Failed to execute script 'entry'") when the goggles went away, and the reason it showed was ffmpeg's last
stderr line (an avfoundation deprecation warning).

The Mac launcher now ends like the Windows launcher's `stream_rounds` (the line "The connection to the goggles
ended (...)."), with exit 0 as the Windows `--once` run, the goggles given back by main()'s finally, and the
connection's own reason instead of the ffmpeg line. No device, no adb: every device call is a fake."""
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT / 'mac', ROOT / 'packaging' / 'macos'):
    sys.path.insert(0, str(p))
import goggles_link_mac as launcher  # noqa: E402
import deadman  # noqa: E402
import eyepiece_pc  # noqa: E402

FFMPEG_TAIL = ('[AVFoundation indev @ 0x1] WARNING: AVCaptureDeviceTypeExternal is deprecated for Continuity '
               'Cameras. Please use AVCaptureDeviceTypeContinuityCamera')


class FakeAdb:
    def __init__(self, path=None):
        self.forwards = []

    def forward(self, port):
        self.forwards.append(port)


def run_main(monkeypatch, raise_exc):
    events = []
    monkeypatch.setattr(sys, 'argv', ['shramko-goggles-link'])
    monkeypatch.setattr(launcher.deploy, 'find_adb', lambda path=None: 'adb')
    monkeypatch.setattr(launcher.deploy, 'Adb', FakeAdb)
    # never the real guard of this PC: a copy of the program may run there
    monkeypatch.setattr(launcher.instance_guard, 'acquire', lambda name=None, log=None: SimpleNamespace(
        release=lambda: events.append(('guard free', None))))
    monkeypatch.setattr(launcher, 'already_deployed', lambda adb: True)     # adopted: no USB, no deploy
    monkeypatch.setattr(launcher, 'say', lambda msg='': events.append(('say', msg)))
    monkeypatch.setattr(deadman, 'install', lambda *a, **k: None)
    monkeypatch.setattr(launcher.deploy, 'stop_receiver',
                        lambda adb, log=None, warn=None: events.append(('stop', None)) or 'finished')

    def run_stream(module, argv):
        events.append(('stream', argv[:2]))
        raise raise_exc

    monkeypatch.setattr(deadman, 'run_stream', run_stream)
    return launcher.main(), events


def lost(cause='connection closed'):
    return eyepiece_pc.GogglesLost('the goggles stopped answering (%s)' % FFMPEG_TAIL, cause=cause)


def test_goggles_gone_ends_cleanly_with_the_windows_line_then_the_stop(monkeypatch):
    rc, events = run_main(monkeypatch, lost())
    assert rc is None                                       # entry.main: `main() or 0` -> exit 0
    said = [m for kind, m in events if kind == 'say']
    line = 'The connection to the goggles ended (connection closed).'
    assert any(m.startswith(line) for m in said), said
    assert not any('AVCaptureDeviceTypeExternal' in m for m in said), said
    kinds = [k for k, _ in events]
    # the line comes before the stop that gives the goggles back (main()'s finally), and the stop runs once
    assert kinds.count('stop') == 1
    assert max(i for i, (k, m) in enumerate(events) if k == 'say' and m.startswith(line)) < kinds.index('stop')


def test_the_line_says_what_to_do():
    text = launcher.LOST_TEXT % 'connection closed'
    assert 'start this program again' in text and 'connect the goggles' in text


def test_entry_exits_0_on_goggles_gone(monkeypatch):
    import entry
    monkeypatch.setattr(entry, 'libusb_backend', lambda: object())
    run_main(monkeypatch, lost())                           # the same fakes; entry calls launcher.main()
    monkeypatch.setattr(sys, 'argv', ['shramko-goggles-link'])
    assert entry.main([]) == 0


def test_cause_keeps_the_connection_reason_and_the_message_is_unchanged():
    e = eyepiece_pc.GogglesLost('the goggles stopped answering (%s)' % FFMPEG_TAIL,
                                cause='[Errno 54] Connection reset by peer')
    assert str(e) == 'the goggles stopped answering (%s)' % FFMPEG_TAIL      # Windows prints this text as before
    assert launcher.lost_cause(e) == '[Errno 54] Connection reset by peer'
    assert launcher.lost_cause(eyepiece_pc.GogglesLost('cannot reach the receiver')) == 'cannot reach the receiver'
    assert eyepiece_pc.GogglesLost('x').cause is None


def test_other_exceptions_are_not_swallowed(monkeypatch):
    import pytest
    with pytest.raises(ValueError):
        run_main(monkeypatch, ValueError('boom'))


def test_a_second_copy_on_the_same_mac_touches_nothing(monkeypatch):
    """The Mac app (mac-app/) and this launcher take the same guard: two of them would install and stop the
    receiver on the same goggles at once."""
    import pytest
    monkeypatch.setattr(launcher.instance_guard, 'acquire', lambda name=None, log=None: None)
    monkeypatch.setattr(launcher, 'STOP_WAIT_S', 0)         # --stop-receiver waits for a copy that is ending
    touched = []
    monkeypatch.setattr(launcher, 'already_deployed', lambda adb: touched.append('adb'))
    monkeypatch.setattr(launcher.deploy, 'find_adb', lambda path=None: 'adb')
    monkeypatch.setattr(launcher.deploy, 'deploy', lambda *a, **k: touched.append('deploy'))
    monkeypatch.setattr(launcher.deploy, 'stop_receiver', lambda *a, **k: touched.append('stop') or 'finished')
    monkeypatch.setattr(launcher, 'reach_service_mode', lambda adb: touched.append('usb'))
    monkeypatch.setattr(deadman, 'install', lambda *a, **k: touched.append('deadman'))
    said = []
    monkeypatch.setattr(launcher, 'say', said.append)
    monkeypatch.setattr(sys, 'argv', ['shramko-goggles-link'])
    with pytest.raises(SystemExit) as e:
        launcher.main()
    assert e.value.code == 3 and touched == [] and 'already running' in said[-1]
    monkeypatch.setattr(sys, 'argv', ['shramko-goggles-link', '--stop-receiver'])
    launcher.main()                                         # the rescue is never refused
    assert touched == ['stop']


def test_the_guard_is_free_again_after_the_stop(monkeypatch):
    _rc, events = run_main(monkeypatch, lost())
    assert [k for k, _m in events][-2:] == ['stop', 'guard free']
