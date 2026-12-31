"""window_check: a refresh interval that does not move forward is refused, before any file is read."""
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / 'goggles-mods' / 'sim' / 'window_check.py'


@pytest.mark.parametrize('value', ['0', '-1', '-10000'])
def test_a_refresh_interval_that_never_advances_is_refused(value):
    # The files do not exist. Reading one would end in a traceback, so the clear error with
    # the name of the option proves that the check comes first.
    done = subprocess.run(
        [sys.executable, '-X', 'utf8', str(SCRIPT), 'no-such-trace', 'no-such-dump',
         '--refresh-us', value],
        capture_output=True, text=True)
    assert done.returncode == 2
    assert '--refresh-us must be greater than 0' in done.stderr
    assert 'Traceback' not in done.stderr


def test_a_refresh_interval_that_advances_is_read_as_before():
    # One microsecond is odd but usable: the check must not stop it.
    done = subprocess.run(
        [sys.executable, '-X', 'utf8', str(SCRIPT), 'no-such-trace', 'no-such-dump',
         '--refresh-us', '1'],
        capture_output=True, text=True)
    assert done.returncode != 2
    assert '--refresh-us' not in done.stderr
