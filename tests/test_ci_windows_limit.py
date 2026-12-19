"""CI time limit of the gates on Windows (lead, 18.12.2026, train 1.8.1).

The whole suite (G4) outgrew CI's 2700 s on windows-2022: passing runs took 2193-2309 s, three runs stopped at 2700 s
at 97-99 % (about 2780 s). The Windows gates get 4200 s (about 2780 s + 50 %); Linux keeps 2700 s, and the step and
job limits in minutes leave room for that plus G3 and the setup steps. macos.yml is not touched.
"""
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CI = os.path.join(ROOT, '.github', 'workflows', 'ci.yml')
STEP = '- name: Gates G1-G4, G6, links (G2 Linux only, G3 Windows only)'
G3_AND_SETUP_S = 600          # G3 took 227.5 s on windows-2022 (run 50309832604); the rest is margin


def _lines():
    with open(CI, encoding='utf-8') as fh:
        return fh.read().splitlines()


def _minutes(value, os_name):
    """The minutes a `timeout-minutes:` value gives on one matrix os: a number or `matrix.os == 'X' && A || B`."""
    value = value.strip()
    if value.isdigit():
        return int(value)
    m = re.fullmatch(r"\$\{\{\s*matrix\.os == '([\w.-]+)' && (\d+) \|\| (\d+)\s*\}\}", value)
    assert m, value
    return int(m.group(2)) if os_name == m.group(1) else int(m.group(3))


def _step():
    lines = _lines()
    at = next(i for i, ln in enumerate(lines) if ln.strip() == STEP)
    tmin = next(ln.split(':', 1)[1] for ln in lines[at:at + 3] if ln.strip().startswith('timeout-minutes:'))
    run = next(i for i in range(at, len(lines)) if lines[i].strip() == 'run: |')
    indent = len(lines[run]) - len(lines[run].lstrip()) + 2
    body = []
    for ln in lines[run + 1:]:
        if ln.strip() and len(ln) - len(ln.lstrip()) < indent:
            break
        body.append(ln[indent:])
    return tmin, [ln for ln in body if ln.strip() and not ln.lstrip().startswith('#')]


def _limit(os_name):
    """The --timeout the step's script passes on one runner os (RUNNER_OS Linux or Windows), read line by line."""
    limit = None
    for ln in _step()[1]:
        m = re.fullmatch(r'limit=(\d+)', ln.strip())
        if m:
            limit = int(m.group(1))
        m = re.fullmatch(r'if \[ "\$RUNNER_OS" != "Linux" \]; then (.*); fi', ln.strip())
        if m and os_name != 'Linux':
            for part in m.group(1).split(';'):
                k = re.fullmatch(r'\s*limit=(\d+)\s*', part)
                if k:
                    limit = int(k.group(1))
        if 'scripts/gates.py' in ln:
            assert '--timeout "$limit"' in ln, ln
            return limit
    raise AssertionError('no gates.py line in the step')


def _job_minutes(os_name):
    lines = _lines()
    at = next(i for i, ln in enumerate(lines) if ln.strip() == 'gates:')
    tmin = next(ln.split(':', 1)[1] for ln in lines[at:at + 12] if ln.startswith('    timeout-minutes:'))
    return _minutes(tmin, os_name)


def test_windows_gates_get_4200_s_and_linux_keeps_2700_s():
    assert _limit('Windows') == 4200
    assert _limit('Linux') == 2700


def test_the_step_and_job_minutes_hold_the_windows_limit_and_linux_is_unchanged():
    tmin = _step()[0]
    assert _minutes(tmin, 'windows-2022') * 60 >= 4200 + G3_AND_SETUP_S
    assert _minutes(tmin, 'ubuntu-24.04') == 55
    assert _job_minutes('windows-2022') > _minutes(tmin, 'windows-2022')
    assert _job_minutes('ubuntu-24.04') == 65
