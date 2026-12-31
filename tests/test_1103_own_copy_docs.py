"""Lane 1103-own-copy-docs: a person's AI agent can repair the program on the person's own PC with the documents alone.

Text checks only: no goggles, no adb, no network. They hold what an outside agent stumbled over in the trial of
29.12.2026: the only way offered was a pull request, the NDK stood in the way of a program that needs no build, the
versions stood in three places with three values, and folders of our own computer stood in the instructions."""
import re
import subprocess
from pathlib import Path

import pytest

from gui import community

ROOT = Path(__file__).resolve().parents[1]
GUIDE = 'docs/your-own-copy.md'
FAULTS = 'docs/known-faults.md'


def read(name):
    return (ROOT / name).read_text(encoding='utf-8')


def section(text, title):
    """The text under the heading `title`, up to the next heading of the same or a higher level."""
    m = re.search(r'^(#+) %s\s*$' % re.escape(title), text, re.M)
    assert m, title
    end = re.search(r'^#{1,%d} ' % len(m.group(1)), text[m.end():], re.M)
    return text[m.end():m.end() + end.start()] if end else text[m.end():]


# ---- two ways, the own copy first ------------------------------------------------------------------------------

@pytest.mark.parametrize('name', ['README.md', 'CONTRIBUTING.md', 'docs/agent-map.md', FAULTS])
def test_every_entrance_leads_to_the_guide(name):
    assert 'your-own-copy.md' in read(name)


def test_the_prompt_of_the_window_offers_both_ways(monkeypatch):
    monkeypatch.setattr(community.utm, 'program_version', lambda: '1.10.3')
    prompt = community.CommunityApi(None, None).build_with_us('no picture')['prompt']
    own, send = prompt.index('1. Repair it for me, on my own PC.'), prompt.index('2. Send the change to the project.')
    assert own < send and GUIDE in prompt[own:send]
    assert 'official' in prompt[own:send] and 'I press Start myself' in prompt[own:send]
    assert 'pull request' not in prompt[:send] and 'never touch my goggles' in prompt[send:]
    assert 'What I want to fix or add: no picture.' in prompt


# ---- one list of what is needed --------------------------------------------------------------------------------

def test_the_list_has_the_versions_of_ci_and_of_the_window():
    need = section(read(GUIDE), 'What you need')
    ci = read('.github/workflows/ci.yml')
    pins = dict(re.findall(r'\b(pytest|ruff|pyusb)==([\d.]+)', ci))
    pins.update(re.findall(r'^(pywebview)==([\d.]+)', read('requirements-gui.txt'), re.M))
    assert set(pins) == {'pytest', 'ruff', 'pyusb', 'pywebview'}
    install = re.search(r'pip install (.+)', section(read(GUIDE), 'Take it and start it')).group(1).split()
    assert sorted(install) == sorted('%s==%s' % p for p in pins.items())
    for name, version in pins.items():
        row = next(x for x in need.splitlines() if x.startswith('|') and '`%s`' % name in x)
        assert version in row, name


@pytest.mark.parametrize('name', ['README.md', *('docs/i18n/README.%s.md' % x for x in ('es', 'hu', 'it', 'pl', 'zh-Hans'))])
def test_a_start_from_source_needs_no_ndk_and_the_same_versions(name):
    block = next(b for b in re.findall(r'```\w*\n(.*?)```', read(name), re.S) if 'git clone' in b)
    assert 'build.sh' not in block and 'NDK' not in block
    if name == 'README.md':             # the one-button law (tests/test_one_button_guard.py): it names the page, not the command
        assert GUIDE in block and 'pip install' not in block
        return
    install = re.search(r'pip install (.+)', block).group(1).split()
    assert set(install) <= set(re.search(r'pip install (.+)', read(GUIDE)).group(1).split()) and len(install) == 2


def test_the_ready_receiver_files_are_where_the_guide_says():
    need = section(read(GUIDE), 'What you need')
    assert '`goggles-mods/dist/`' in need and 'SHA256SUMS.txt' in need
    assert (ROOT / 'goggles-mods/dist/SHA256SUMS.txt').is_file() and (ROOT / 'goggles-mods/dist/eyepiece_bridge').is_file()
    assert 'def test_sha256sums_match_dist' in read('tests/test_receiver_build_fixes.py')


# ---- nothing of our own computer -------------------------------------------------------------------------------

OURS = re.compile(r'[/\\]_tools\b|/c/dev/|C:[/\\]+dev[/\\]+(?:_tools|_upstream|ggl-wt)', re.I)
# the journals of the work, and the build script of the N3 receiver (its own lane)
# the files that steer agents change in a pull request of their own, their checks are in test_1103_own_copy_agents.py
STEERING = ('AGENTS.md', 'AGENT_SETUP.md', 'CLAUDE.md', 'llms.txt')
NOT_HERE = ('docs/wip/', 'goggles-mods/dist-n3-video0/build.sh', *STEERING)


def outside_files():
    names = subprocess.run(['git', 'ls-files', '*.md', '*.txt', '*.sh'], cwd=ROOT, capture_output=True, text=True,
                           encoding='utf-8', check=True).stdout.splitlines()
    return [n for n in names if not n.startswith(NOT_HERE)] + [GUIDE, FAULTS]


def test_no_document_or_build_script_names_a_folder_of_our_computer():
    found = ['%s: %s' % (n, m.group(0)) for n in outside_files() for m in OURS.finditer(read(n))]
    assert found == []


@pytest.mark.parametrize('name', ['goggles-mods/build.sh', 'tools/goggles-recv/lvrelay/build.sh'])
def test_a_build_without_ndkbin_says_what_to_set(name):
    text = read(name)
    ask = text.index('set NDKBIN')
    assert 'NDKBIN="${NDKBIN:-}"' in text and 'exit 1' in text[ask:ask + 200]
    assert ask < text.index('mkdir -p "$OUT"')                 # before anything is written


# ---- the own copy stays inside the limits ----------------------------------------------------------------------

def test_the_guide_keeps_the_goggles_side_out_of_an_own_copy():
    text = ' '.join(section(read(GUIDE), 'What you may change').split())
    for word in ('receiver', 'SELinux', 'watchdog', 'order of Stop', '`/system`', 'warnings', 'checksums', 'one-copy lock'):
        assert word in text.split('What we do not teach', 1)[1], word
    assert 'share one lock' in ' '.join(read(GUIDE).split())


@pytest.mark.parametrize('name', [GUIDE, FAULTS])
def test_no_promise_and_no_verdict_about_a_model(name):
    text = re.sub(r'"[^"]*"', '', ' '.join(read(name).split()).lower())      # without what a program itself printed
    for phrase in ('not supported', 'unsupported', 'nobody tested', 'will repair it for you', 'guarantee'):
        assert phrase not in text, phrase


def test_the_build_label_of_the_guide_is_one_the_program_knows():
    label = re.search(r"set `__build__ = '(\w+)'`", read(GUIDE)).group(1)
    assert label == 'my' and re.search(r"^__build__ = ''$", read('shramko_goggles_link.py'), re.M)


def test_the_guide_names_no_release_that_the_next_one_makes_old():
    # The commands say X.Y.Z (the person's version) and NEW: a number in them is out of date with the next release.
    text = read(GUIDE)
    commands = re.findall(r'```powershell\n(.*?)```', text, re.S) + re.findall(r'`(git [^`]+)`', text)
    assert len(commands) > 5 and any('vX.Y.Z' in c for c in commands) and any('vNEW' in c for c in commands)
    assert [c for c in commands if re.search(r'(?<![=\d.])v?1\.\d+\.\d+', c)] == []       # ==1.2.1 is a package
    assert '`X.Y.Z` stands for the version' in ' '.join(text.split())
    # true for good: the releases without __build__ are done
    assert '**1.10.3 and older have no `__build__` line.**' in text


# ---- the known faults ------------------------------------------------------------------------------------------

def rows():
    lines = [x for x in read(FAULTS).splitlines() if x.startswith('|')]
    return [[c.strip() for c in x.strip('|').split('|')] for x in lines[2:]]


def test_there_are_at_most_fifteen_rows_and_each_is_complete():
    assert 0 < len(rows()) <= 15
    assert all(len(r) == 6 and all(r) for r in rows())


@pytest.mark.parametrize('row', rows() if (ROOT / FAULTS).is_file() else [], ids=lambda r: r[0][:40])
def test_a_row_names_code_tests_and_sources_that_exist(row):
    _seen, _cause, place, check, repaired, source = row
    files = re.findall(r'`([\w./-]+\.py)`', place)
    names = [n for n in re.findall(r'`([A-Za-z_]\w+)`', place) if n != 'mods']
    code = ''.join(read(f) for f in files)
    assert files and names
    for n in names:
        assert re.search(r'\b(?:def|class) %s\b|^%s\b.* = ' % (n, n), code, re.M), n
    tests = re.findall(r'`((?:tests|scripts)/\w+\.py)[^`]*`', check)
    assert tests and all((ROOT / t).is_file() for t in tests)
    version = re.search(r'\d+\.\d+\.\d+', repaired).group(0)
    assert (ROOT / 'docs' / 'releases' / (version + '.md')).is_file()
    assert re.findall(r'\]\(((?:releases/)?[\w.]+\.md)\)', source)
