"""1.6.7 (lane fix-a F9, report A-20261209-0021): a 360 start on a PC without Chrome and Edge says so in the window.

The sender refuses through argparse, the launcher says the line and ends with exit code 2 and no text: the window
showed "The session stopped with a problem." Fakes only."""
import sys
from pathlib import Path

import eyepiece_pc as ep
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from gui import stream, texts  # noqa: E402


class S:
    def _emit(self, name, payload):
        pass


def core(monkeypatch, said):
    """The window's run of a launcher that says `said` and refuses with exit code 2 -> (code, text, Problem lines)."""
    c = stream.LauncherCore.__new__(stream.LauncherCore)
    events = stream.Events(S(), 'web360')
    problems = []

    class Launcher:
        Fatal = type('Fatal', (Exception,), {})

        @staticmethod
        def main(options, hooks):
            events.line(said)
            raise SystemExit(2)
    import threading
    c.stopping, c.requested = threading.Event(), threading.Event()
    for name, fn in (('launcher', lambda: Launcher), ('_after', lambda code: None), ('_close_log', lambda s: None),
                     ('_problem_line', problems.append)):
        monkeypatch.setattr(c, name, fn, raising=False)
    monkeypatch.setattr(stream, 'WindowHooks', lambda *a: None)
    return c.run(['--web360'], events) + (problems,)


@pytest.mark.parametrize('exe', ['eyepiece_pc.py', 'C:\\Users\\a b\\ShramkoGogglesLink (1).exe'])
def test_the_window_says_chrome(monkeypatch, capsys, exe):
    import web360.browser
    monkeypatch.setattr(sys, 'argv', [exe])            # a second download is called '... (1).exe'
    monkeypatch.setattr(ep, 'WEB360_OS', True)
    monkeypatch.setattr(web360.browser, 'find_browser', lambda: None)
    with pytest.raises(SystemExit):
        ep.parse_args(['--web360=youtube'])
    line = capsys.readouterr().err.splitlines()[-1]
    code, text, problems = core(monkeypatch, '%s: nothing was started' % line)      # launcher sender_args
    assert code == 2 and 'Chrome' in text and '--' not in text
    assert problems == [text]                                                       # the report gets its reason
    assert text == texts.NO_CHROME == texts.window_text(text)                       # shown, in the window's language


def test_a_refusal_without_a_reason_stays_as_it_was(monkeypatch):
    code, text, problems = core(monkeypatch, 'The goggles are ready.')
    assert (code, text, problems) == (2, '', [])
