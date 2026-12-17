"""#22: `--display N` is refused with the name of the option to use (`--monitor <n|name>`).

`--display` is the sender's own name for the monitor (`eyepiece-pc/eyepiece_pc.py`, adapter 0's output); the
launcher takes `--monitor <n|name>` instead (since 1.4.0), and `stream_options()` never forwards `--display`.
Before this change the launcher refused it as "unknown option", which did not say where to look.

No device step runs here: the refusal happens before `start_log`, the instance guard, adb, USB and the goggles.
"""
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / 'eyepiece-pc'):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import shramko_goggles_link as sl  # noqa: E402


@pytest.fixture
def said(monkeypatch):
    out = []
    monkeypatch.setattr(sl, 'say', lambda text='': out.append(text))

    def no_run(*a, **k):
        raise AssertionError('the run went on past the option check')
    monkeypatch.setattr(sl, 'start_log', no_run)     # never further than the refusal
    return out


@pytest.mark.parametrize('argv', [['--display', '1'], ['--display=1'], ['--display'],
                                  ['--fps=100', '--display', '1'],
                                  ['--experimental-bridge', '--display=1']])
def test_display_is_refused_and_points_at_monitor(argv, said):
    with pytest.raises(SystemExit) as e:
        sl.main(list(argv), hooks=types.SimpleNamespace())
    assert str(e.value.code) == ('--display is not an option of this launcher: '
                                 'use --monitor <n|name> instead: nothing was started')
    assert sl.usage() in said                        # the full option list is printed, as for any wrong option


def test_the_name_of_the_option_to_use():
    assert sl.wrong_name('--display') == ('--display', '--monitor <n|name>')
    assert sl.wrong_name('--display=1') == ('--display', '--monitor <n|name>')
    assert sl.wrong_name('--monitor') is None        # a real option is not touched
    assert sl.wrong_name('--nope') is None           # anything else stays "unknown option"


def test_an_unknown_option_keeps_its_own_message(said):
    with pytest.raises(SystemExit) as e:
        sl.main(['--nope'], hooks=types.SimpleNamespace())
    assert str(e.value.code) == "unknown option '--nope': nothing was started"


def test_monitor_is_still_forwarded_in_both_forms():
    assert '--monitor=1' in sl.stream_options(['--monitor', '1'])
    assert '--monitor=1' in sl.stream_options(['--monitor=1'])
    assert not [o for o in sl.stream_options(['--monitor=1']) if o.startswith('--display')]
