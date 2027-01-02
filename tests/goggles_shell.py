# SPDX-License-Identifier: AGPL-3.0-or-later
"""The shell texts this program sends to the goggles, run by a real POSIX shell against made-up goggles: a folder tree.

Why (1.10.4): the parsers' tests give them a made answer, so a text whose joined parts lost one `;` stayed green while the
goggles' shell read two echoes as one and a field never came. Here the text itself runs, as `adb shell` would run it.

The goggles are a folder with data/, vendor/, proc/, sys/, system/; the text's absolute paths point into it (`/data/x` ->
`./data/x`, the shell stands in the folder) and are put back in the answer. Commands only Android has (pidof, getprop,
getenforce, df and mount of /vendor) and toybox' words for a missing or refused path are shell functions. Nothing else of the
text is changed. No adb, no device."""
import ast
import builtins
import importlib
import os
import re
import subprocess
from pathlib import Path

from watchdog_harness import REPO, find_sh  # noqa: F401 - REPO: the tests of the texts

SH = find_sh()
NO_SH = 'no POSIX shell on this computer (Git Bash on Windows, sh on Linux and Mac): the shell texts are not run'
TOPS = 'data|vendor|proc|sys|system|cache'
# an absolute path at the start of a word. Not inside a pattern (`*sh?/data/...`, `^/vendor/`, `"/(vendor|data)/"`): the made
# files hold the goggles' own absolute paths, so a pattern matches them as it is
_PATH = re.compile(r'(?<![\w.?*^}(|"])/(?=(?:%s)(?:[/\s;")\']|$))' % TOPS)
_BACK = re.compile(r'(?<![\w.])\./(?=(?:%s)\b)' % TOPS)
BAD = re.compile(r'syntax error|unexpected|unterminated|command not found|: not found', re.I)

STUBS = r'''
_no() { _t=$1; shift; for _a; do case " $_DENIED " in *" $_a "*) echo "$_t: $_a: Permission denied" >&2; return 1;; esac; done; }
cat() { _no cat "$@" && command cat "$@"; }
head() { _no head "$@" && command head "$@"; }
tail() { _no tail "$@" && command tail "$@"; }
cut() { _no cut "$@" && command cut "$@"; }
ls() {
    _o=; _r=0
    case "$1" in -*) _o=$1; shift;; esac
    for _p; do
        case " $_DENIED " in *" $_p "*) echo "ls: $_p: Permission denied" >&2; _r=1; continue;; esac
        if [ -e "$_p" ]; then command ls $_o "$_p"; else echo "ls: $_p: No such file or directory" >&2; _r=1; fi
    done
    return $_r
}
pidof() {
    _o=
    for _n; do [ -f "./sim/pidof_$_n" ] && _o="$_o $(command cat "./sim/pidof_$_n")"; done
    [ -n "$_o" ] && echo $_o
}
getprop() {
    if [ -n "$1" ]; then sed -n "s/^\[$1\]: \[\(.*\)\]$/\1/p" ./sim/props; else command cat ./sim/props; fi
}
getenforce() { command cat ./sim/getenforce; }
readlink() { command cat "$1"; }
mount() { echo "/dev/block/mmcblk0p15 on /vendor type ext4 (ro,seclabel,relatime)"; }
df() {
    echo "Filesystem 1K-blocks Used Available Use% Mounted on"
    echo "/dev/block/mmcblk0p15 200000 80000 120000 40% /vendor"
}
if ! command stat -c %i . >/dev/null 2>&1; then
    stat() {
        [ -e "$3" ] || return 1
        case "$2" in %i) command ls -di "$3" | { read _i _r; echo "$_i"; };; %Y) command stat -f %m "$3";; esac
    }
fi
if ! command -v sha256sum >/dev/null 2>&1; then sha256sum() { shasum -a 256 "$@"; }; fi
'''


def cmdline(*words):
    """/proc/<pid>/cmdline as the kernel gives it: every word ends with a NUL."""
    return ''.join(w + '\0' for w in words)


def flock(ino, pid=500):
    return f'1: FLOCK  ADVISORY  WRITE {pid} fd:05:{ino} 0 EOF\n'


class Tree:
    """Made-up goggles. `shell()` is what deploy_goggles3.Adb.shell is to the program."""

    def __init__(self, root):
        self.root, self.denied, self.calls = Path(root), [], []
        self.props = {}
        for d in ('data/local/tmp', 'vendor', 'proc', 'sys', 'system/bin', 'sim'):
            self.dir('/' + d)
        self.selinux('Enforcing')

    def at(self, path):
        # Windows has no ':' in a file name; Git Bash shows this character as one (soc:bootmode)
        return self.root / (path.lstrip('/').replace(':', '\uf03a') if os.name == 'nt' else path.lstrip('/'))

    def dir(self, path):
        self.at(path).mkdir(parents=True, exist_ok=True)

    def put(self, path, text='', mode=0o644):
        p = self.at(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text if isinstance(text, bytes) else text.encode('utf-8'))
        p.chmod(mode)

    def deny(self, *paths):
        self.denied += paths

    def selinux(self, word):
        """'Enforcing', 'Permissive', or 'denied': with their protection on the goggles refuse the question itself."""
        self.denied = [p for p in self.denied if p != '/sys/fs/selinux/enforce']
        self.put('/sim/getenforce', 'getenforce: Permission denied\n' if word == 'denied' else word + '\n')
        self.put('/sys/fs/selinux/enforce', '0' if word == 'Permissive' else '1')
        if word == 'denied':
            self.deny('/sys/fs/selinux/enforce')

    def program(self, name, pid, cmd=(), start=1000, maps=(), **files):
        """A process: pidof finds it by `name`; its cmdline, its start time in ticks and the files it maps."""
        self.at('/sim').mkdir(exist_ok=True)
        with open(self.at('/sim/pidof_' + name), 'a', encoding='ascii', newline='\n') as f:
            f.write(f'{pid} ')
        d = f'/proc/{pid}/'
        self.put(d + 'cmdline', cmdline(*(cmd or (name,))))
        self.put(d + 'stat', ' '.join([str(pid), f'({name})', 'S', *map(str, range(4, 22)), str(start), '0']) + '\n')
        self.put(d + 'maps', ''.join(f'7f00000000-7f00001000 r-xp 00000000 fd:05 77 {m}\n' for m in maps))
        for k, v in files.items():
            self.put(d + k, v)

    def ino(self, path):
        """The file's number as the shell's own `stat -c %i` prints it (what /proc/locks would name)."""
        return self.shell(f'stat -c %i {path}').strip()

    def shell(self, cmd, check=False, timeout=60):
        self.calls.append(cmd)
        self.put('/sim/props', ''.join(f'[{k}]: [{v}]\n' for k, v in self.props.items()))
        text = '_DENIED="%s"\n%s\n%s\n' % (' '.join('.' + p for p in self.denied), STUBS, _PATH.sub('./', cmd))
        self.put('/sim/cmd.sh', text)
        r = subprocess.run([SH, 'sim/cmd.sh'], cwd=str(self.root), capture_output=True, stdin=subprocess.DEVNULL, timeout=60)
        err = r.stderr.decode('utf-8', 'replace')
        assert not BAD.search(err), 'the shell did not understand the text: %s' % err[-600:]
        return _BACK.sub('/', r.stdout.decode('utf-8', 'replace').replace('\r\n', '\n'))


def parses(text):
    """What `sh -n` says about a text: '' when the shell reads it, nothing of it is run."""
    r = subprocess.run([SH, '-n'], input=text.encode('utf-8'), capture_output=True, timeout=60)
    return '' if r.returncode == 0 and not r.stderr else r.stderr.decode('utf-8', 'replace') or 'exit code %d' % r.returncode


# A command word that follows a closed quote with only blanks between: two parts were joined without their `;`, and the shell
# takes the second command for more words of the first. `sh -n` calls that correct.
_WORD = r'(?:echo|if|for|while|case|cat|rm|kill|touch|mkdir|chmod|mount|getprop|setprop|busybox|sync|exit)\b'
_QUOTED = re.compile(r'"(?:[^"\\$]|\\.|\$\((?:[^()"]|"[^"]*"|\([^()]*\))*\)|\$)*"|\'[^\']*\'')


def swallowed(text):
    """The places where a command word would be read as an argument, or [] when every join has its separator."""
    out = []
    for line in text.splitlines():
        if line.lstrip().startswith('#'):
            continue
        flat = _QUOTED.sub('Q', line)
        out += [m.group(0) for m in re.finditer(r'Q[ \t]+%s' % _WORD, flat)]
        out += [m.group(0) for m in re.finditer(r'\becho [\w=.@]+[ \t]+(?:echo|if|for|while|case)\b', flat)]
    return out


# -- the texts themselves, out of the source ----------------------------------------------------------------------------
SENDS = ('shell', 'one_shot', 'shot', 'exec_out')       # the calls whose first argument goes to the goggles' shell
_TEXTY = re.compile(r'\$\(|; |&& |\|\| |\| |2>&1|2>/dev/null|^(?:cat|ls|rm|touch|getprop|sh|busybox|tail|kill|mount|stat|setprop) |^#!/')
_COMMANDS = re.compile(r'\b(?:echo|cat|ls|rm|touch|getprop|setprop|sh|busybox|tail|kill|pkill|mount|stat|pidof|grep|dd|chmod)\b')
_PROSE = re.compile(r'[a-z]{3,} (?:the|this|and|is|are|on|in) (?!-)')


def _is_text(v):
    return isinstance(v, str) and bool(_TEXTY.search(v) and _COMMANDS.search(v)) and (
        v.startswith('#!') or not _PROSE.search(_QUOTED.sub('', v)))


def constants(module):
    """{name: text}: the shell texts a module holds in its own names, alone or in a list."""
    out = {}
    for k, v in vars(module).items():
        if k.startswith('__'):
            continue
        many = isinstance(v, (tuple, list))
        for i, x in enumerate(v if many else [v]):
            x = getattr(x, 'cmd', x)
            if _is_text(x):
                out['%s[%d]' % (k, i) if many else k] = x
    return out


def inline(module, samples):
    """({place: text}, [place]): the texts written where they are sent (a literal, an f-string, a join, or a local name set in
    the same function), with `samples` for the local values; second, the calls that only hand on what they were given."""
    tree = ast.parse(Path(module.__file__).read_text(encoding='utf-8'))
    names = {**vars(builtins), **vars(module), **samples}
    out, handed = {}, []
    for fn in [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]:
        for call in [n for n in ast.walk(fn) if isinstance(n, ast.Call) and n.args]:
            name = getattr(call.func, 'attr', getattr(call.func, 'id', ''))
            if name not in SENDS:
                continue
            where, arg = '%s:%s' % (fn.name, call.lineno), call.args[0]
            exprs = [arg]
            if isinstance(arg, ast.Name) and arg.id not in vars(module):
                exprs = [a.value for a in ast.walk(fn) if isinstance(a, ast.Assign)
                         and any(isinstance(t, ast.Name) and t.id == arg.id for t in a.targets)]
            if not exprs or isinstance(arg, ast.Starred):
                handed.append(where)
            for i, e in enumerate(exprs):
                try:
                    text = eval(compile(ast.Expression(e), where, 'eval'), dict(names))      # noqa: S307 - our own source
                except NameError as err:
                    raise AssertionError('%s %s: a new local value in a shell text; give it a sample (%s)' % (
                        module.__name__, where, err)) from None
                if isinstance(text, str):
                    out['%s#%d' % (where, i)] = text
    return out, handed


def texts_of(name, samples):
    module = importlib.import_module(name)
    found, handed = inline(module, samples)
    return {**constants(module), **found}, handed
