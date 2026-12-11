"""L4 of #111: the Linux launcher's own options, and what it hands to the sender (eyepiece_pc).

No goggles, no USB, no adb: the device calls are the recorders of test_platform_cleanup._rig, and the stream is a
recorder that keeps the sender's argv."""
import pytest

import deadman
from test_platform_cleanup import _rig

LINUX = 'linux/goggles_link_linux.py'
BASE = ['--source', 'desktop', '--headtrack']      # what every stream gets from the launcher


def _launcher(monkeypatch, argv):
    module, calls = _rig(monkeypatch, LINUX, argv)
    monkeypatch.setattr(deadman, 'run_stream', lambda _sender, stream_argv: calls.append(('stream', stream_argv)))
    return module, calls


def _streamed(calls):
    return [c[1] for c in calls if c[0] == 'stream']


def test_no_option_streams_the_desktop_with_head_tracking(monkeypatch):
    module, calls = _launcher(monkeypatch, [])
    module.main()
    assert _streamed(calls) == [BASE]


def test_source_test_streams_the_test_pattern(monkeypatch):
    module, calls = _launcher(monkeypatch, ['--source', 'test'])
    module.main()
    assert _streamed(calls) == [['--source', 'test', '--headtrack']]


def test_sender_options_reach_the_sender_in_their_order(monkeypatch):
    module, calls = _launcher(monkeypatch, ['--encoder', 'libx264', '--fps', '60', '--source', 'test'])
    module.main()
    assert _streamed(calls) == [['--source', 'test', '--headtrack', '--encoder', 'libx264', '--fps', '60']]


@pytest.mark.parametrize('argv', [['--redeploy'], ['--adb', '/opt/adb'], ['--no-restore']])
def test_launcher_options_are_not_passed_to_the_sender(monkeypatch, argv):
    module, calls = _launcher(monkeypatch, argv)
    module.main()
    assert _streamed(calls) == [BASE]


def test_adb_option_names_the_adb_program(monkeypatch):
    module, calls = _launcher(monkeypatch, ['--adb', '/opt/platform-tools/adb'])
    module.main()
    assert calls[0] == ('adb', '/opt/platform-tools/adb')


def test_unknown_source_stops_before_anything(monkeypatch, capsys):
    module, calls = _launcher(monkeypatch, ['--source', 'camera'])
    with pytest.raises(SystemExit) as stop:
        module.main()
    assert stop.value.code == 2 and calls == []
    assert "invalid choice: 'camera'" in capsys.readouterr().err


@pytest.mark.parametrize('argv, text', [
    (['--encoder', 'h264_bogus'], 'argument --encoder: invalid choice'),
    (['--fps', '61'], 'argument --fps: invalid choice'),
    (['--bogus-option'], 'unrecognized arguments: --bogus-option'),
], ids=['encoder', 'fps', 'unknown'])
def test_a_refused_sender_option_stops_before_adb_usb_and_the_goggles(monkeypatch, capsys, argv, text):
    module, calls = _launcher(monkeypatch, argv)
    with pytest.raises(SystemExit) as stop:
        module.main()
    assert stop.value.code == 2 and calls == []          # no adb, no USB, nothing on the goggles
    out = capsys.readouterr().out
    assert text in out and out.rstrip().endswith('nothing was started')
    assert len(out.strip().splitlines()) == 1            # one line, not argparse's usage text


def test_stop_receiver_is_never_refused_for_a_stream_option(monkeypatch):
    """The rescue stop streams nothing: a stream option it does not use must not keep the goggles from being given
    back."""
    module, calls = _launcher(monkeypatch, ['--stop-receiver', '--encoder', 'h264_bogus'])
    module.main()
    assert calls == [('adb', 'adb'), ('stop_receiver',)]


def test_detect_does_not_check_stream_options(monkeypatch, capsys):
    module, calls = _launcher(monkeypatch, ['--detect', '--fps', '61'])

    class Goggles:
        iface_summary = ['fake interface']

        def detect(self):
            return {'model': 'fake'}

    monkeypatch.setattr(module, 'wait_for_goggles', lambda: Goggles())
    module.main()
    assert calls == []                                   # read-only: no adb, no deploy, no stream
    assert "Detect: {'model': 'fake'}" in capsys.readouterr().out


def test_no_stream_deploys_and_does_not_stream(monkeypatch, capsys):
    module, calls = _launcher(monkeypatch, ['--no-stream'])
    module.main()
    assert ('deploy',) in calls and _streamed(calls) == []
    assert 'Deployed. Stream with:' in capsys.readouterr().out
