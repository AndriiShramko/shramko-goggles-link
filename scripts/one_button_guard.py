"""The one-button guard (lane 187-one-button).

The owner's law (docs: .claude/skills/goggles/references/one-button.md): the program never asks anyone to
install anything or to do a manual step Windows / macOS could do for them. This scans every text a person can
see on Windows - the i18n files, the GUI text module, the strings the program prints or raises to the user,
the README and the user-facing docs - and reports any that ask to install software, run as administrator, do a
step by hand, or set a network address. Each known, allowed exception is in ALLOW with a reason and an owner.

It is pure static analysis: it reads files, opens no device and runs nothing. `scan(root)` returns the list of
un-allowed violations; the test tests/test_one_button_guard.py fails on any. Run it by hand with:
    python -X utf8 scripts/one_button_guard.py
"""
import ast
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# What a person must never be asked to do (case-insensitive). The address patterns catch "set ... 192.168..."
# and "set the address"; the install/admin patterns catch the package managers and elevation requests.
PATTERNS = [
    ('install-manager', re.compile(r'\b(winget|choco|scoop)\b|\b(brew|pip|pip3|apt|apt-get|dnf|yum|pacman)\s+install', re.I)),
    ('zadig', re.compile(r'\bzadig\b', re.I)),
    ('install-dji-assistant', re.compile(r'install\s+DJI\s+Assistant|DJI\s+Assistant\s+2\s+installed|'
                                         r'Assistant\s+2\s+\(Consumer', re.I)),
    ('run-as-admin', re.compile(r'\b(run|running)\s+(it\s+)?as\s+(an\s+)?administrator|as\s+Administrator\b', re.I)),
    ('by-hand', re.compile(r'\bby\s+hand\b', re.I)),
    ('set-address', re.compile(r'\bset\s+(?:a\s+)?(?:static\s+)?(?:the\s+)?(?:IP\s+)?address\b|\bset\s+192\.168', re.I)),
]

# Text surfaces that are user-facing Python strings: a string is scanned when it is an argument to one of these
# calls, or when it is assigned to an UPPER_CASE name that ends in one of the text suffixes. Logging sinks
# (log_only / log) are not user-facing and are not scanned.
SINK_FUNCS = {'say', 'print'}
SINK_SUFFIX = re.compile(r'(Error|Refused|Fatal)$')
NAME_SUFFIX = re.compile(r'^[A-Z][A-Z0-9_]*(TEXT|HINT|LINE|LINES|NOTICE|SENTENCE|MSG|MESSAGE|WAIT|STOP|WORDS|'
                         r'NOTE|STEP|STEPS|ADVICE|REMIND|READY|FOUND|WARN|WARNING|TITLE|LABEL|BODY|ASK|CONSENT|'
                         r'MANUAL|DRIVER|CARD|ENCODER|CAPTURE|CHROME|ASSISTANT|BUSY)$')

PY_SURFACES = ['shramko_goggles_link.py']
PY_DIRS = ['orchestrator', 'gui']
GUI_TEXT_FULL = os.path.join('gui', 'texts.py')     # the GUI text module: every literal is user-facing
MD_FILES = ['README.md', os.path.join('docs', 'FAQ.md'), os.path.join('docs', 'warnings.md')]
I18N_DIR = os.path.join('gui', 'ui', 'i18n')

# Known, allowed exceptions: (file substring, pattern name or '*', snippet or None, reason, owner). A match is
# allowed when the file path contains `file`, the pattern matches `pattern` (or '*'), and (when `snippet` is set)
# the matched text contains `snippet`. Every entry says who owns it and why it is not a request to the person.
ALLOW = [
    # 187-n3-whole: the N3 one-button picture path (n3_adb, n3_screen, n3_transport, n3_onebutton,
    # n3_firmware) is scanned like every other file -- it binds WinUSB itself and asks for no
    # install / administrator / address step. No wildcard; a new flagged string must be fixed or get
    # its own one-line allowance with a reason.
    # macOS and Linux are not the Windows one-button work of this lane; the owner's note is 1.9.0.
    ('mac-app/', '*', None, '1.9.0 (macOS, owner)', 'mac'),
    ('linux/', '*', None, '1.9.0 (Linux, owner)', 'linux'),
    ('Guidance.swift', '*', None, '1.9.0 (macOS app, owner)', 'mac'),
    # Descriptive, not a request: these say the program does it, or that something is NOT needed / NOT in winget.
    ('README.md', 'by-hand', 'you do not pick a file by hand',
     'says the program installs it so you do not do it by hand', 'docs'),
    ('docs/FAQ.md', 'by-hand', 'nothing needs to be set by hand',
     'says no manual step is needed (hybrid-GPU tuning is automatic)', 'docs'),
    ('docs/warnings.md', 'install-manager', 'package managers (winget',
     'says the download is NOT in winget, not a request to install', 'docs'),
    ('gui/ui/i18n/', 'by-hand', 'one started by hand',
     'describes another program the person opened, not an instruction', 'gui'),
    ('gui/ui/i18n/', 'by-hand', 'copy it by hand',
     'a fallback when the clipboard is blocked; copying shown text is not a setup step', 'gui'),
    ('gui/ui/i18n/', 'by-hand', 'written into the file by hand',
     'describes a value the person already typed, not an instruction', 'gui'),
    ('gui/ui/i18n/', 'by-hand', 'over the live video of a drone carried by hand',
     'says how the AR gates were checked (we carried the drone), not an instruction', 'gui'),
    # Source-run developer paths: the installed program bundles these, so a person never sees them.
    ('orchestrator/bridge_goggles2.py', 'install-manager', 'pip install pyusb',
     'source-run only; the installed program bundles PyUSB (and refuses a planted copy)', 'dev'),
    ('orchestrator/bridge_goggles2.py', 'by-hand', 'chosen by hand (--encoder',
     'describes the console --encoder the person gave, not a setup step (encoder text, lane 187-small)', '187-small'),
]


def _allowed(path, name, text):
    rel = path.replace('\\', '/')
    for frag, pat, snippet, _reason, _owner in ALLOW:
        if frag in rel and (pat == '*' or pat == name) and (snippet is None or snippet in (text or '')):
            return True
    return False


def _hits(text):
    return [name for name, rx in PATTERNS if rx.search(text or '')]


def _strings_in(node):
    """Every string literal under an expression node (handles concatenation, f-strings, tuples, %-format)."""
    out = []
    for n in ast.walk(node):
        if isinstance(n, ast.Constant) and isinstance(n.value, str):
            out.append(n.value)
    return out


def _scan_python(path, rel, full):
    """Violations in one Python file. `full`=True scans every literal (the GUI text module)."""
    try:
        tree = ast.parse(open(path, encoding='utf-8').read())
    except (OSError, SyntaxError):
        return []
    docstrings = set()
    for n in ast.walk(tree):
        if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            ds = ast.get_docstring(n, clean=False)
            if ds is not None and n.body and isinstance(n.body[0], ast.Expr):
                docstrings.add(id(n.body[0].value))
    found = []

    def report(strings, line):
        joined = '  '.join(strings)
        for name in _hits(joined):
            if not _allowed(rel, name, joined):
                found.append((rel, line, name, joined[:160]))

    if full:
        for n in ast.walk(tree):
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docstrings:
                report([n.value], n.lineno)
        return found

    for n in ast.walk(tree):
        if isinstance(n, ast.Call):
            fn = n.func
            name = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, 'id', '')
            if name in SINK_FUNCS or SINK_SUFFIX.search(name or ''):
                strings = [s for a in n.args for s in _strings_in(a)]
                if strings:
                    report(strings, n.lineno)
        elif isinstance(n, (ast.Assign, ast.AnnAssign)):
            targets = n.targets if isinstance(n, ast.Assign) else [n.target]
            names = [t.id for t in targets if isinstance(t, ast.Name)]
            if any(NAME_SUFFIX.match(nm) for nm in names) and n.value is not None:
                report(_strings_in(n.value), n.lineno)
    return found


def _scan_json(path, rel):
    found = []
    try:
        data = json.load(open(path, encoding='utf-8'))
    except (OSError, ValueError):
        return []

    def walk(v):
        if isinstance(v, str):
            for name in _hits(v):
                if not _allowed(rel, name, v):
                    found.append((rel, 0, name, v[:160]))
        elif isinstance(v, dict):
            for x in v.values():
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
    walk(data)
    return found


def _scan_md(path, rel):
    found = []
    try:
        lines = open(path, encoding='utf-8').read().splitlines()
    except OSError:
        return []
    for i, line in enumerate(lines, 1):
        for name in _hits(line):
            if not _allowed(rel, name, line):
                found.append((rel, i, name, line.strip()[:160]))
    return found


def scan(root=ROOT):
    found = []
    for rel in PY_SURFACES:
        found += _scan_python(os.path.join(root, rel), rel, full=False)
    for d in PY_DIRS:
        base = os.path.join(root, d)
        for dirpath, _dirs, files in os.walk(base):
            for f in files:
                if f.endswith('.py'):
                    p = os.path.join(dirpath, f)
                    rel = os.path.relpath(p, root)
                    found += _scan_python(p, rel, full=(rel.replace('\\', '/') == GUI_TEXT_FULL.replace('\\', '/')))
    i18n = os.path.join(root, I18N_DIR)
    if os.path.isdir(i18n):
        for f in sorted(os.listdir(i18n)):
            if f.endswith('.json'):
                found += _scan_json(os.path.join(i18n, f), os.path.join(I18N_DIR, f))
    for rel in MD_FILES:
        found += _scan_md(os.path.join(root, rel), rel)
    return sorted(set(found))


def main():
    found = scan()
    for rel, line, name, text in found:
        print('%s:%s  [%s]  %s' % (rel, line, name, text))
    print('one-button guard: %d violation(s)' % len(found))
    return 1 if found else 0


if __name__ == '__main__':
    sys.exit(main())
