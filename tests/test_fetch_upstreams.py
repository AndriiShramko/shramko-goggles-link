"""#112 part 2: the pinned upstream commits are in one file, scripts/upstreams.txt, which fetch_upstreams.ps1 and
fetch_upstreams.sh both read. The other files that name a commit must agree with it, and each script is run on small
local git repositories (no network): the .sh with bash outside Windows, the .ps1 wherever a PowerShell is found."""
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

import bridge_goggles2 as bridge

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / 'scripts'
SHA = re.compile(r'[0-9a-f]{40}')
SH = 'fetch_upstreams.sh'
PS1 = 'fetch_upstreams.ps1'
POWERSHELL = shutil.which('powershell') or shutil.which('pwsh')


def text(path):
    return (REPO / path).read_text(encoding='utf-8')


def pins():
    """{name: (url, commit, pull request or '-')} of scripts/upstreams.txt."""
    rows = [line.split() for line in text('scripts/upstreams.txt').splitlines()
            if line.strip() and not line.startswith('#')]
    assert all(len(r) == 4 for r in rows), rows
    assert len({r[0] for r in rows}) == len(rows)
    return {r[0]: tuple(r[1:]) for r in rows}


def test_the_list_is_well_formed():
    assert text('scripts/upstreams.txt').isascii()
    assert set(pins()) == {'goggles-bridge', 'toolya', 'natartos', 'OpenN3Display'}
    for name, (url, commit, pr) in pins().items():
        assert url.startswith('https://github.com/') and url.endswith('/%s.git' % name)
        assert SHA.fullmatch(commit), name
        assert pr == '-' or pr.isdigit(), name


@pytest.mark.parametrize('script', [SH, PS1])
def test_the_scripts_read_the_list_and_hold_no_commit(script):
    source = text('scripts/' + script)
    assert 'upstreams.txt' in source
    assert not SHA.search(source) and 'github.com' not in source


def test_the_other_files_name_the_same_commits():
    commit = {name: row[1] for name, row in pins().items()}
    assert bridge.PINNED_COMMIT == commit['goggles-bridge']
    assert SHA.search(text('orchestrator/goggles_bridge.sha256')).group() == commit['goggles-bridge']
    assert re.search(r'^PIN=(\w+)', text('goggles-mods/build.sh'), re.M).group(1) == commit['natartos']
    third_party = text('THIRD_PARTY.md').splitlines()
    for name, (url, sha, _) in pins().items():
        rows = [r for r in third_party if r.startswith('| [%s](%s)' % (name, url[:-len('.git')]))]
        assert rows, name
        assert all('`%s' % sha[:7] in r for r in rows), name


def test_the_hint_names_the_script_of_this_system():
    script = PS1 if os.name == 'nt' else SH
    assert script in bridge.FETCH_HINT and (SCRIPTS / script).is_file()


def git(repo, *args):
    r = subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.invalid', '-c', 'commit.gpgsign=false',
                        '-C', str(repo), *args], capture_output=True, text=True, check=True)
    return r.stdout.strip()


def make_upstream(folder):
    """A repository with three commits: the pinned one, a newer one on the branch, and one only in pull request 5."""
    folder.mkdir()
    git(folder, 'init', '-q')
    shas = []
    for n in ('pinned', 'newer', 'pull request'):
        (folder / 'file.txt').write_text(n + '\n', encoding='utf-8')
        git(folder, 'add', 'file.txt')
        git(folder, 'commit', '-q', '-m', n)
        shas.append(git(folder, 'rev-parse', 'HEAD'))
    git(folder, 'update-ref', 'refs/pull/5/head', shas[2])
    git(folder, 'reset', '-q', '--hard', shas[1])
    return shas


RUNNERS = [
    pytest.param(SH, ['bash'], id='sh', marks=pytest.mark.skipif(
        os.name == 'nt' or not shutil.which('bash'), reason='the .sh is for Linux and macOS')),
    pytest.param(PS1, [POWERSHELL, '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File'], id='ps1',
                 marks=pytest.mark.skipif(not POWERSHELL, reason='no PowerShell here')),
]


@pytest.fixture
def sandbox(tmp_path):
    """run(script, command, list text) in a copy of scripts/, so that nothing is written in this repository."""
    root = tmp_path / 'a repo'                      # a space in the path, as in many Windows user folders
    (root / 'scripts').mkdir(parents=True)

    def run(script, command, listing):
        shutil.copy(SCRIPTS / script, root / 'scripts' / script)
        (root / 'scripts' / 'upstreams.txt').write_text(listing, encoding='ascii')
        return subprocess.run([*command, str(root / 'scripts' / script)], cwd=tmp_path, capture_output=True,
                              text=True, timeout=300, stdin=subprocess.DEVNULL)
    run.root = root
    return run


@pytest.mark.parametrize('script, command', RUNNERS)
def test_a_script_checks_out_every_pinned_commit(script, command, sandbox, tmp_path):
    one, two = make_upstream(tmp_path / 'one'), make_upstream(tmp_path / 'two')
    listing = '# comment\n\none  %s  %s  -\ntwo  %s  %s  5' % (      # no newline at the end of the last line
        (tmp_path / 'one').as_uri(), one[0], (tmp_path / 'two').as_uri(), two[2])
    for _ in range(2):                              # the second run finds the folders there
        r = sandbox(script, command, listing)
        assert r.returncode == 0, r.stdout + r.stderr
        assert 'Upstreams ready' in r.stdout
        assert git(sandbox.root / '_upstream' / 'one', 'rev-parse', 'HEAD') == one[0]
        assert git(sandbox.root / '_upstream' / 'two', 'rev-parse', 'HEAD') == two[2]
    # a pin that moved is followed in a folder that is already there
    r = sandbox(script, command, listing.replace(one[0], one[1]))
    assert r.returncode == 0, r.stdout + r.stderr
    assert git(sandbox.root / '_upstream' / 'one', 'rev-parse', 'HEAD') == one[1]


@pytest.mark.parametrize('script, command', RUNNERS)
@pytest.mark.parametrize('line', ['one  file:///nowhere  ' + 'a' * 40, 'one  file:///nowhere  ' + 'a' * 40 + '  -  x'])
def test_a_script_stops_at_a_malformed_line(script, command, line, sandbox):
    r = sandbox(script, command, line + '\n')
    assert r.returncode != 0
    assert 'expected 4 fields' in r.stdout + r.stderr
    assert not (sandbox.root / '_upstream' / 'one').exists()
