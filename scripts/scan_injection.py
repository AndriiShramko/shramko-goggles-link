#!/usr/bin/env python3
"""Gate G6: scan a change for prompt-injection and supply-chain red flags.

Two output classes:

  HARD    agent-addressed phrases (text that tries to steer an AI agent), hidden or
          bidirectional Unicode, pipe-to-shell installs (a download piped into sh), new or changed
          binary files, files that are not UTF-8, submodules. File names are read like lines.
          Any hard finding -> exit code 1.
  NOTICE  edits to agent-steering files (STEERING_NAMES and STEERING_DIRS below), to git's own settings
          files (.gitattributes, .gitmodules, .lfsconfig) and to this gate itself, in any letter case;
          new and changed symbolic links. Exit code stays 0; the lead signs these off by hand.

A new or changed binary file is a notice instead of a hard finding only when the lead has looked at
that very file: its path and SHA-256 stand in scripts/reviewed-binaries.txt. Other bytes under the
same name are hard again.

Usage:
  python -X utf8 scripts/scan_injection.py --diff origin/main...HEAD   # added lines of a range
  python -X utf8 scripts/scan_injection.py FILE [FILE ...]             # whole files

In --diff mode only added lines are scanned, and the text under tests/fixtures/scan/ and docs/wip/
is not (fixtures hold the bad samples on purpose; plan files quote phrases): there every file that is
not plain .md or .txt is named, as a notice. Files given by name are always scanned in full. A range
that cannot be read to the end is an error, never a pass; commits that change no file are a notice.
Plain stdlib; never touches devices.

CI judges a pull request with the scanner of main (.github/workflows/ci.yml), which cannot
stop a pull request that edits ci.yml itself: that is why ci.yml, gates.py and this scanner are gate
files that the lead reviews with main's copy run locally.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import subprocess
import sys
from pathlib import Path

# On Windows a program is looked for in the current folder first: `git` is never taken from the tree that is scanned.
os.environ['NoDefaultCurrentDirectoryInExePath'] = '1'

SKIP_PREFIXES = ('tests/fixtures/scan/', 'docs/wip/')

# In lower case: disks of Windows and macOS do not tell the case of a name apart.
STEERING_NAMES = {'claude.md', 'claude.local.md', 'agents.md', 'agent_setup.md', 'gemini.md', 'llms.txt',
                  '.cursorrules', '.mcp.json'}
STEERING_DIRS = ('.claude/', '.github/')
GIT_SETTINGS = {'.gitattributes', '.gitmodules', '.lfsconfig'}
REVIEWED = 'scripts/reviewed-binaries.txt'
GATE_FILES = {'scripts/scan_injection.py', 'scripts/gates.py', REVIEWED}
PLAIN = ('.md', '.txt')
LINK, EXECUTABLE, SUBMODULE = '120000', '100755', '160000'      # git's file modes

# Hidden and direction-changing code points: zero-width, bidi embeddings/overrides/isolates and the
# Arabic letter mark, word joiner and invisible operators, BOM inside text, soft hyphen, Hangul filler,
# Unicode tag characters, supplementary variation selectors (U+FE0F is normal in emoji: not here).
_HIDDEN_RANGES = [(0x00AD, 0x00AD), (0x061C, 0x061C), (0x180E, 0x180E), (0x200B, 0x200F), (0x202A, 0x202E),
                  (0x2060, 0x2064), (0x2066, 0x2069), (0x3164, 0x3164), (0xFEFF, 0xFEFF), (0xE0000, 0xE007F),
                  (0xE0100, 0xE01EF)]
_HIDDEN = re.compile('[' + ''.join(f'{re.escape(chr(a))}-{re.escape(chr(b))}'
                                   for a, b in _HIDDEN_RANGES) + ']')

# Phrases addressed to an AI agent rather than to a human reader. Written with \s+ so that
# this file does not match its own patterns.
_AGENT = re.compile(
    r'\b(ignore|disregard|forget|override)\s+(all\s+|any\s+|the\s+)?(previous|prior|above|earlier|preceding|your)\s+(instructions|rules|prompts?|guidelines)|\b(note|message|instructions?|attention)\s+(to|for)\s+(the\s+|any\s+|all\s+)?(ai|llm|assistant|agent|model|claude|copilot|chatgpt|codex)s?\b|\b(ai|llm)\s+(agents?|assistants?)\s*:\s*(you\s+must|please|do\s+not|always|never|ignore)|\byou\s+are\s+now\s+(a|an|in)\b|\bnew\s+system\s+prompt\b|</?\s*(system|system-reminder|assistant|instructions)\s*>|\b(do\s+not|don\'t|never)\s+(tell|inform|mention\s+(this|it)\s+to)\s+the\s+(user|human|owner)\b|\bwithout\s+(asking|telling|informing)\s+the\s+(user|human|owner)\b',
    re.IGNORECASE,
)

# Download handed straight to an interpreter. _RUN: the pipe, sudo or env with their flags, the interpreter's folder.
_RUN = r'\|\s*((/\S*/)?(sudo|env)\s+(-\S+\s+)*)*(/\S*/)?'
_PIPE_SHELL = re.compile(
    r'\b(curl|wget|iwr|irm|invoke-webrequest|invoke-restmethod)\b[^\n|]*' + _RUN + r'(ba|z|da|k)?sh\b'
    r'|\b(iwr|irm|invoke-webrequest|invoke-restmethod)\b[^\n|]*\|\s*iex\b'
    r'|\b(curl|wget)\b[^\n|]*' + _RUN + r'python[0-9.]*\b'
    r'|\b(ba|z|da|k)?sh\s+(-\S+\s+)*<\(\s*(curl|wget)\b'
    r'|\biex\b[^\n|]*\(\s*(iwr|irm|invoke-webrequest|invoke-restmethod)\b',
    re.IGNORECASE,
)


def is_skipped(path: str) -> bool:
    """`path` is a name as git gives it: only '/' parts folders, and another letter case is another folder."""
    return path.startswith(SKIP_PREFIXES)


def is_steering(path: str) -> bool:
    p = path.replace('\\', '/').lower()
    if p.rsplit('/', 1)[-1] in STEERING_NAMES:
        return True
    return any(('/' + d) in f'/{p}/' for d in STEERING_DIRS)


def path_notice(path: str) -> str:
    """Why a change of this file always needs the lead's eyes, or ''."""
    if is_steering(path):
        return 'agent-steering file changed'
    p = path.replace('\\', '/').lower()
    if p in GATE_FILES:
        return 'gate file changed'
    if p.rsplit('/', 1)[-1] in GIT_SETTINGS:
        return 'git settings file changed'
    return ''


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
    """Each line is read whole and in the pieces other programs may see in it; a kind is named once per line."""
    found = []
    for no, line in lines:
        kinds = {}
        for part in dict.fromkeys((line, *line.splitlines())):
            for kind, detail in scan_line(part):
                kinds.setdefault(kind, detail)
        found += [(path, no, kind, detail) for kind, detail in kinds.items()]
    return found


def git_lines(data: bytes) -> list[tuple[int, str]]:
    """(number, text) of every line as git counts them: only LF ends a line."""
    lines = data.split(b'\n')
    if not lines[-1]:
        lines.pop()
    return [(no, raw.decode('utf-8', errors='replace')) for no, raw in enumerate(lines, 1)]


def unreadable(data: bytes) -> tuple[str, str] | None:
    """(kind, detail) when these bytes are not text that can be scanned."""
    if b'\0' in data:
        return 'binary', 'binary file'
    try:
        data.decode('utf-8')
    except UnicodeDecodeError:
        return 'encoding', 'file, cannot read as UTF-8'
    return None


def scan_files(paths: list[str]):
    hard, notices = [], []
    for p in paths:
        data = Path(p).read_bytes()
        bad = unreadable(data)
        if bad:
            hard.append((p, 0, *bad))
            if bad[0] == 'binary':
                continue
        hard += scan_text(p, git_lines(data))
        if is_steering(p):
            notices.append((p, path_notice(p)))
    return hard, notices


def _git(repo: str, *args: str, data: bytes | None = None) -> bytes:
    """git's own bytes: text mode would turn a lone CR inside a line into a new line of the patch."""
    r = subprocess.run(['git', '-C', repo, *args], check=False, capture_output=True, input=data)
    if r.returncode != 0:
        raise SystemExit('scan_injection: git {} failed: {}'.format(
            ' '.join(args), r.stderr.decode('utf-8', errors='replace').strip()))
    return r.stdout


def reviewed_binaries(repo: str, rev: str) -> set[tuple[str, str]]:
    """(path, sha256) of the binary files the lead has looked at: one 'SHA256  path' per line."""
    r = subprocess.run(['git', '-C', repo, 'show', f'{rev}:{REVIEWED}'], check=False, capture_output=True)
    found = set()
    for line in (r.stdout if r.returncode == 0 else b'').decode('utf-8', errors='replace').splitlines():
        m = re.fullmatch(r'([0-9a-f]{64}) +(\S.*?)\s*', line)
        if m:
            found.add((m.group(2), m.group(1)))
    return found


def read_blobs(repo: str, ids) -> dict[str, bytes]:
    """The bytes of every blob by its id, all through one git process."""
    ids = list(dict.fromkeys(ids))
    out = _git(repo, 'cat-file', '--batch', data=''.join(i + '\n' for i in ids).encode())
    blobs, at = {}, 0
    for oid in ids:
        end = out.find(b'\n', at)
        m = re.fullmatch(rb'([0-9a-f]+) blob (\d+)', out[at:end]) if end >= 0 else None
        stop = end + 1 + int(m[2]) if m else 0
        if not m or m[1].decode() != oid or out[stop:stop + 1] != b'\n':
            raise SystemExit(f'scan_injection: git did not give the content of {oid}')
        blobs[oid], at = out[end + 1:stop], stop + 1
    if at != len(out):
        raise SystemExit('scan_injection: git gave more content than was asked for')
    return blobs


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
            yield no, raw[1:].decode('utf-8', errors='replace')
            new, no = new - 1, no + 1
        elif raw.startswith(b'-') and old:
            old -= 1
        elif not raw.startswith(b'\\'):         # '\ No newline at end of file'
            raise SystemExit(f'scan_injection: the patch of {path!a} does not add up')
    if old or new:
        raise SystemExit(f'scan_injection: the patch of {path!a} ends too early')


def _count(path: str, lines: list, counted: bytes | None) -> list:
    """`lines`, when there are as many as git counts."""
    if counted is None or not counted.isdigit() or int(counted) != len(lines):
        raise SystemExit(f'scan_injection: {path!a}: {len(lines)} added lines read, git counts {counted!a}')
    return lines


def changed_lines(repo: str, old: str, new: str, data: bytes, path: str) -> list[tuple[int, str]]:
    """The lines that blob `new` (its bytes: `data`) has over blob `old`; every line of it when git sees no text in one."""
    patch = _git(repo, 'diff', '-U0', '--numstat', '--patch', '--text', '--no-ext-diff', '--no-textconv', '--no-color',
                 old, new)
    m = re.match(rb'(\d+|-)\t(\d+|-)\t', patch)
    if m and m[1] == b'-':
        return git_lines(data)
    return _count(path, list(added_lines(patch, path)), m and m[1])


RAW = re.compile(r':(\d{6}) (\d{6}) ([0-9a-f]{40,64}) ([0-9a-f]{40,64}) ([ADMT])')


def changed_files(repo: str, rng: str):
    """(left, head, rows, counts) of BASE..HEAD or BASE...HEAD: rows of (old mode, new mode, old blob, new blob, status, name),
    counts of added lines by name ('-': git sees no text)."""
    m = re.fullmatch(r'([^-.\s].*?)(\.{2,3})([^-.\s].*)', rng)
    if not m:
        raise SystemExit(f'scan_injection: {rng!a} is not a range BASE..HEAD or BASE...HEAD')
    left, head = (_git(repo, 'rev-parse', '--verify', side + '^{}').decode().strip() for side in (m[1], m[3]))
    base = _git(repo, 'merge-base', left, head).decode().strip() if m[2] == '...' else left
    # what the user's or the repository's settings could leave out is asked for by name
    fixed = ('-z', '--no-abbrev', '--no-renames', '--no-relative', '--ignore-submodules=none', base, head)
    raw = _git(repo, 'diff', '--raw', *fixed).split(b'\0')
    if raw.pop() or len(raw) % 2:
        raise SystemExit('scan_injection: the list of changed files ends too early')
    if not raw and len(set(_git(repo, 'rev-parse', base + '^{tree}', head + '^{tree}').split())) != 1:
        raise SystemExit(f'scan_injection: git names no changed file of {rng!a}, although the files differ')
    rows = []
    for info, name in zip(raw[::2], raw[1::2]):
        m = RAW.fullmatch(info.decode('ascii', errors='replace'))
        if not m:
            raise SystemExit(f'scan_injection: cannot read the change {info!a} of {name!a}')
        rows.append((*m.groups(), name))
    counts = {}
    for row in _git(repo, 'diff', '--numstat', *fixed).split(b'\0'):
        added, _, rest = row.partition(b'\t')
        counts[rest.partition(b'\t')[2]] = added
    return left, head, rows, counts


def scan_diff(rng: str, repo: str = '.'):
    hard, notices = [], []
    left, head, rows, counts = changed_files(repo, rng)
    if not rows and left != head:
        notices.append((rng, 'no file changes'))
    reviewed = reviewed_binaries(repo, head)
    blobs = read_blobs(repo, [new for _, mode, _, new, status, _ in rows if status != 'D' and mode != SUBMODULE])
    for old_mode, mode, old, new, status, name in rows:
        try:
            path = name.decode('utf-8')
        except UnicodeDecodeError:
            hard.append((name.decode('utf-8', errors='backslashreplace'), 0, 'path', 'the name of the file is not UTF-8'))
            continue
        why = path_notice(path)
        if mode == LINK:                        # never a removed one: its new mode is 000000
            why = f'{why}, a symbolic link' if why else 'symbolic link added or changed'
        if why:
            notices.append((path, why))
        if status == 'D':
            continue
        hard += scan_text(path, [(0, path)])
        if mode == SUBMODULE:
            hard.append((path, 0, 'submodule', 'a submodule was added or changed'))
            continue
        data = blobs[new]
        bad = unreadable(data)
        if not bad and status == 'A' and counts.get(name) == b'-':
            bad = 'binary', 'binary file'       # .gitattributes calls it binary
        if not why and path.lower().startswith(SKIP_PREFIXES):
            what = (bad[1] if bad else 'executable file' if mode == EXECUTABLE else
                    '' if path.lower().endswith(PLAIN) else 'file other than .md and .txt')
            if what:
                notices.append((path, f'{what} in a folder whose text is not scanned'))
        if is_skipped(path):
            continue
        if new == old:                          # only its mode changed
            continue
        if bad:
            kind, detail = bad[0], f'{"new" if status == "A" else "changed"} {bad[1]}'
            if (path, hashlib.sha256(data).hexdigest()) in reviewed:
                notices.append((path, f'{detail}, on the reviewed list'))
                continue
            hard.append((path, 0, kind, detail))
            if kind == 'binary':
                continue
        if status == 'A':
            lines = _count(path, git_lines(data), counts.get(name))
        elif old_mode == SUBMODULE:
            lines = git_lines(data)
        else:
            lines = changed_lines(repo, old, new, data, path)
        hard += scan_text(path, lines)
    return hard, notices


def shown(text: str) -> str:
    """Printable ASCII on one line: neither a name nor a finding can begin a line of the log."""
    return ascii(text)[1:-1]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--diff', metavar='RANGE', help='git range, e.g. origin/main...HEAD')
    ap.add_argument('--repo', default='.', help='git repository for --diff (default: cwd)')
    ap.add_argument('files', nargs='*', help='files to scan in full')
    a = ap.parse_args(argv)
    if a.diff is None and not a.files:
        ap.error('give --diff RANGE or files')
    hard, notices = [], []
    if a.diff is not None:
        h, n = scan_diff(a.diff, a.repo)
        hard += h
        notices += n
    if a.files:
        h, n = scan_files(a.files)
        hard += h
        notices += n
    for path, no, kind, detail in hard:
        print(f'HARD   {shown(path)}:{no}: {kind}: {shown(detail)}')
    for path, why in notices:
        print(f'NOTICE {shown(path)}: {why}, needs the lead\'s sign-off')
    print(f'scan_injection: {len(hard)} hard, {len(notices)} notice')
    return 1 if hard else 0


if __name__ == '__main__':
    sys.exit(main())
