#!/usr/bin/env python3
"""Run the lane/CI gates G1-G6 and the relative-link check; one line per gate.

  python -X utf8 scripts/gates.py                       # all gates
  python -X utf8 scripts/gates.py --only G1,G4          # a subset
  python -X utf8 scripts/gates.py --skip G2 --base origin/main

G1 DUML self-check, G2 sender self-test (needs ffmpeg), G3 simulated waiting scenes,
G4 unit tests, G5 ruff, G6 injection scan of BASE...HEAD, LINKS relative links in
the top-level and docs/ Markdown files (docs/wip/ excluded).
G9 (opt-in, --with-g9) latency probe on the fake target: segment A p95 <= 40 ms; needs a desktop session
and a GPU, so not on hosted CI runners. It opens no USB device.
G7 (build) and G8 (live goggles) are the lead's and are not run here. Nothing here opens USB
devices or calls adb against a device. Full output of each gate goes to logs/gates/<gate>.log.
Exit code 0 only when every selected gate passed.
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable


def gate_commands(base: str) -> dict[str, list[str]]:
    return {
        'G1': [PY, '-X', 'utf8', 'orchestrator/duml.py'],
        'G2': [PY, '-X', 'utf8', 'eyepiece-pc/selftest.py', '--source', 'test', '--frames', '300',
               '--encoder', 'libx264'],
        'G3': [PY, '-X', 'utf8', 'scripts/simulate_waiting.py'],
        'G4': [PY, '-X', 'utf8', '-m', 'pytest', '-q', 'tests'],
        'G5': [PY, '-m', 'ruff', 'check', '.'],
        'G6': [PY, '-X', 'utf8', 'scripts/scan_injection.py', '--diff', f'{base}...HEAD'],
        # G9 is opt-in (--with-g9 or --only G9): needs a desktop session and a GPU, fake receiver only.
        'G9': [PY, '-X', 'utf8', 'tools/latprobe/latprobe.py', '--target', 'fake', '--seconds', '10',
               '--max-p95', '40'],
    }


_LINK = re.compile(r'\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+"[^"]*")?\s*\)')


def markdown_files() -> list[Path]:
    files = sorted(ROOT.glob('*.md'))
    files += sorted(p for p in (ROOT / 'docs').rglob('*.md')
                    if 'wip' not in p.relative_to(ROOT / 'docs').parts)
    return files


def check_links() -> tuple[int, list[str]]:
    """Return (rc, report lines): rc 1 when a relative link points at a missing path."""
    missing = []
    for md in markdown_files():
        text = md.read_text(encoding='utf-8', errors='replace')
        text = re.sub(r'```.*?```', '', text, flags=re.DOTALL)
        for m in _LINK.finditer(text):
            target = m.group(1)
            if re.match(r'^[a-z][a-z0-9+.-]*:', target, re.IGNORECASE) or target.startswith('#'):
                continue
            path = target.split('#', 1)[0].split('?', 1)[0]
            if not path:
                continue
            dest = (ROOT / path.lstrip('/')) if path.startswith('/') else (md.parent / path)
            if not dest.exists():
                missing.append(f'{md.relative_to(ROOT).as_posix()}: {target}')
    return (1 if missing else 0), missing


def last_line(text: str) -> str:
    for ln in reversed(text.strip().splitlines()):
        if ln.strip():
            return ln.strip()[:100]
    return ''


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--only', help='comma list, e.g. G1,G4,LINKS')
    ap.add_argument('--skip', default='', help='comma list of gates to skip')
    ap.add_argument('--with-g9', action='store_true', help='also run G9 (latprobe, fake target; needs desktop + GPU)')
    ap.add_argument('--base', default='origin/main', help='base ref for G6 (default origin/main)')
    a = ap.parse_args(argv)

    cmds = gate_commands(a.base)
    names = [n for n in cmds if n != 'G9' or a.with_g9] + ['LINKS']
    if a.only and 'G9' in a.only.upper().split(','):
        names = [n for n in cmds] + ['LINKS']
    if a.only:
        names = [n for n in names if n in a.only.upper().split(',')]
    skip = set(a.skip.upper().split(',')) - {''}
    logdir = ROOT / 'logs' / 'gates'
    logdir.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, PYTHONIOENCODING='utf-8')

    failed = []
    for name in names:
        if name in skip:
            print(f'{name:<5} SKIP')
            continue
        t0 = time.time()
        if name == 'LINKS':
            rc, report = check_links()
            out = '\n'.join(report) + f'\n{len(report)} missing relative link(s)\n'
        else:
            r = subprocess.run(cmds[name], check=False, cwd=ROOT, capture_output=True, text=True,
                               encoding='utf-8', errors='replace', env=env)
            rc, out = r.returncode, (r.stdout or '') + (r.stderr or '')
        (logdir / (f'{name}.log')).write_text(out, encoding='utf-8')
        verdict = 'PASS' if rc == 0 else 'FAIL'
        if rc:
            failed.append(name)
        print(f'{name:<5} {verdict} rc={rc} {time.time() - t0:4.1f}s  {last_line(out)}')
    ran = len([n for n in names if n not in skip])
    tail = (' (' + ', '.join(failed) + ')') if failed else ''
    print(f'gates: {ran} run, {len(failed)} failed{tail}')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
