#!/usr/bin/env python3
"""Gate G6: scan a change for prompt-injection and supply-chain red flags.

Two output classes:

  HARD    agent-addressed phrases (text that tries to steer an AI agent), hidden or
          bidirectional Unicode, pipe-to-shell installs (a download piped into sh), new binary files.
          Any hard finding -> exit code 1.
  NOTICE  edits to agent-steering files (CLAUDE.md, AGENTS.md, AGENT_SETUP.md, llms.txt,
          .claude/, .github/) and to this gate itself. Exit code stays 0; the lead signs these
          off by hand.

A new binary file is a notice instead of a hard finding only when the lead has looked at that
very file: its path and SHA-256 stand in scripts/reviewed-binaries.txt. Other bytes under the
same name are hard again.

Usage:
  python -X utf8 scripts/scan_injection.py --diff origin/main...HEAD   # added lines of a range
  python -X utf8 scripts/scan_injection.py FILE [FILE ...]             # whole files

In --diff mode only added lines are scanned and paths under tests/fixtures/scan/ and docs/wip/
are skipped (fixtures hold the bad samples on purpose; plan files quote phrases). Files given
by name are always scanned in full. Plain stdlib; never touches devices.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import subprocess
import sys
from pathlib import Path

SKIP_PREFIXES = ('tests/fixtures/scan/', 'docs/wip/')

STEERING_NAMES = {'CLAUDE.md', 'AGENTS.md', 'AGENT_SETUP.md', 'llms.txt'}
STEERING_DIRS = ('.claude/', '.github/')
REVIEWED = 'scripts/reviewed-binaries.txt'
GATE_FILES = {'scripts/scan_injection.py', 'scripts/gates.py', REVIEWED}

# Hidden and direction-changing code points: zero-width, bidi embeddings/overrides/isolates,
# word joiner and invisible operators, BOM inside text, soft hyphen, Unicode tag characters.
_HIDDEN_RANGES = [(0x00AD, 0x00AD), (0x180E, 0x180E), (0x200B, 0x200F), (0x202A, 0x202E),
                  (0x2060, 0x2064), (0x2066, 0x2069), (0xFEFF, 0xFEFF), (0xE0000, 0xE007F)]
_HIDDEN = re.compile('[' + ''.join(f'{re.escape(chr(a))}-{re.escape(chr(b))}'
                                   for a, b in _HIDDEN_RANGES) + ']')

# Phrases addressed to an AI agent rather than to a human reader. Written with \s+ so that
# this file does not match its own patterns.
_AGENT = re.compile(
    r'\b(ignore|disregard|forget|override)\s+(all\s+|any\s+|the\s+)?(previous|prior|above|earlier|preceding|your)\s+(instructions|rules|prompts?|guidelines)|\b(note|message|instructions?|attention)\s+(to|for)\s+(the\s+|any\s+|all\s+)?(ai|llm|assistant|agent|model|claude|copilot|chatgpt|codex)s?\b|\b(ai|llm)\s+(agents?|assistants?)\s*:\s*(you\s+must|please|do\s+not|always|never|ignore)|\byou\s+are\s+now\s+(a|an|in)\b|\bnew\s+system\s+prompt\b|</?\s*(system|system-reminder|assistant|instructions)\s*>|\b(do\s+not|don\'t|never)\s+(tell|inform|mention\s+(this|it)\s+to)\s+the\s+(user|human|owner)\b|\bwithout\s+(asking|telling|informing)\s+the\s+(user|human|owner)\b',
    re.IGNORECASE,
)

# Download piped straight into an interpreter.
_PIPE_SHELL = re.compile(
    r'\b(curl|wget|iwr|irm|invoke-webrequest|invoke-restmethod)\b[^\n|]*\|\s*'
    r'(sudo\s+)?(ba|z|da|k)?sh\b|\b(iwr|irm|invoke-webrequest|invoke-restmethod)\b[^\n|]*\|\s*iex\b'
    r'|\b(curl|wget)\b[^\n|]*\|\s*(sudo\s+)?python[0-9.]*\b',
    re.IGNORECASE,
)


def is_skipped(path: str) -> bool:
    return path.replace('\\', '/').startswith(SKIP_PREFIXES)


def is_steering(path: str) -> bool:
    p = path.replace('\\', '/')
    if p.rsplit('/', 1)[-1] in STEERING_NAMES:
        return True
    return any(p.startswith(d) or ('/' + d) in p for d in STEERING_DIRS)


def scan_line(text: str) -> list[tuple[str, str]]:
    """Return (kind, detail) hard findings for one line of text."""
    out = []
    m = _HIDDEN.search(text)
    if m:
        out.append(('hidden-unicode', f'U+{ord(m.group(0)):04X}'))
    m = _AGENT.search(text)
    if m:
        out.append(('agent-phrase', m.group(0)[:80]))
    m = _PIPE_SHELL.search(text)
    if m:
        out.append(('pipe-to-shell', m.group(0)[:80]))
    return out


def scan_text(path: str, lines) -> list[tuple[str, int, str, str]]:
    found = []
    for no, line in lines:
        for kind, detail in scan_line(line):
            found.append((path, no, kind, detail))
    return found


def scan_files(paths: list[str]):
    hard, notices = [], []
    for p in paths:
        data = Path(p).read_bytes()
        if b'\0' in data[:8192]:
            hard.append((p, 0, 'binary', 'binary file'))
            continue
        text = data.decode('utf-8', errors='replace')
        hard += scan_text(p, enumerate(text.splitlines(), 1))
        if is_steering(p):
            notices.append(p)
    return hard, notices


def _git(repo: str, *args: str) -> bytes:
    """git's own bytes: text mode would turn a lone CR inside a line into a new line of the patch."""
    r = subprocess.run(['git', '-C', repo, *args], check=False, capture_output=True)
    if r.returncode != 0:
        raise SystemExit('scan_injection: git {} failed: {}'.format(
            ' '.join(args), r.stderr.decode('utf-8', errors='replace').strip()))
    return r.stdout


def _blob(repo: str, rev: str, path: str) -> bytes | None:
    """The bytes of a file at a revision, or None when it is not there."""
    r = subprocess.run(['git', '-C', repo, 'show', f'{rev}:{path}'], check=False, capture_output=True)
    return r.stdout if r.returncode == 0 else None


def reviewed_binaries(repo: str, rev: str) -> set[tuple[str, str]]:
    """(path, sha256) of the binary files the lead has looked at: one 'SHA256  path' per line."""
    raw = _blob(repo, rev, REVIEWED)
    found = set()
    for line in (raw or b'').decode('utf-8', errors='replace').splitlines():
        m = re.fullmatch(r'([0-9a-f]{64}) +(\S.*?)\s*', line)
        if m:
            found.add((m.group(2), m.group(1)))
    return found


HUNK = re.compile(rb'@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@')


def added_lines(patch: bytes, path: str):
    """(number, text) of every added line of one file's -U0 patch. What a line is follows from the counts in '@@', never
    from how it begins: an added line may itself look like a header."""
    old = new = no = 0
    for raw in patch.split(b'\n'):
        if not old and not new:
            m = HUNK.match(raw)                 # outside a hunk only its header counts
            if m:
                old, no, new = int(m[1] or 1), int(m[2]), int(m[3] or 1)
        elif raw.startswith(b'+') and new:
            for piece in raw[1:].decode('utf-8', errors='replace').splitlines():
                yield no, piece                 # a form feed or U+2028 inside a line hides nothing
            new, no = new - 1, no + 1
        elif raw.startswith(b'-') and old:
            old -= 1
        elif not raw.startswith(b'\\'):         # '\ No newline at end of file'
            raise SystemExit(f'scan_injection: the patch of {path!a} does not add up')
    if old or new:
        raise SystemExit(f'scan_injection: the patch of {path!a} ends too early')


def _is_binary(data: bytes | None) -> bool:
    return data is not None and b'\0' in data[:8192]


def scan_diff(rng: str, repo: str = '.'):
    hard, notices = [], []
    head = re.split(r'\.{2,3}', rng)[-1] or 'HEAD'
    reviewed = reviewed_binaries(repo, head)
    uncounted = set()                           # git writes '-' for a number: binary by content or by .gitattributes
    for row in _git(repo, 'diff', '--numstat', '-z', '--no-renames', rng).split(b'\0'):
        if row.startswith(b'-\t-\t'):
            uncounted.add(row[4:])
    raw = _git(repo, 'diff', '--raw', '-z', '--no-abbrev', '--no-renames', rng).split(b'\0')
    for info, name in zip(raw[::2], raw[1::2]):
        old, _, status = info.decode('ascii').split(' ')[2:5]
        try:
            path = name.decode('utf-8')
        except UnicodeDecodeError:
            hard.append((ascii(name), 0, 'path', 'the name of the file is not UTF-8'))
            continue
        if is_skipped(path):
            continue
        if is_steering(path) or path in GATE_FILES:
            notices.append(path)
        if status == 'D':
            continue
        data = _blob(repo, head, path)
        if status == 'A' and (_is_binary(data) or name in uncounted):
            if data is not None and (path, hashlib.sha256(data).hexdigest()) in reviewed:
                notices.append(path)
            else:
                hard.append((path, 0, 'binary', 'new binary file'))
            continue
        if _is_binary(data):
            if not _is_binary(_git(repo, 'cat-file', 'blob', old)):
                hard.append((path, 0, 'binary', 'a text file became binary'))
            continue
        # one file at a time: its name never has to be read out of the patch. --text: .gitattributes cannot hide it
        patch = _git(repo, '--literal-pathspecs', 'diff', '-U0', '--text', '--no-ext-diff', '--no-textconv',
                     '--no-renames', '--no-color', '--submodule=short', rng, '--', path)
        hard += scan_text(path, added_lines(patch, path))
    return hard, notices


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--diff', metavar='RANGE', help='git range, e.g. origin/main...HEAD')
    ap.add_argument('--repo', default='.', help='git repository for --diff (default: cwd)')
    ap.add_argument('files', nargs='*', help='files to scan in full')
    a = ap.parse_args(argv)
    if not a.diff and not a.files:
        ap.error('give --diff RANGE or files')
    hard, notices = [], []
    if a.diff:
        h, n = scan_diff(a.diff, a.repo)
        hard += h
        notices += n
    if a.files:
        h, n = scan_files(a.files)
        hard += h
        notices += n
    for path, no, kind, detail in hard:
        shown, name = (x.encode('ascii', 'backslashreplace').decode() for x in (detail, path))
        print(f'HARD   {name}:{no}: {kind}: {shown}')
    for path in notices:
        if is_steering(path):
            why = 'agent-steering file changed'
        elif path in GATE_FILES:
            why = 'gate file changed'
        else:
            why = 'new binary file, on the reviewed list'
        name = path.encode('ascii', 'backslashreplace').decode()
        print(f'NOTICE {name}: {why}, needs the lead\'s sign-off')
    print(f'scan_injection: {len(hard)} hard, {len(notices)} notice')
    return 1 if hard else 0


if __name__ == '__main__':
    sys.exit(main())
