"""DCO job of .github/workflows/ci.yml (lead 39, 17.12.2026): every commit of a pull request, merge commits aside,
carries a `Signed-off-by:` line, else a clear error that points to CONTRIBUTING.md. The step's own shell script is
cut out of the workflow and run on a temporary repository (git and bash; skipped where either is missing)."""
import os
import re
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CI = os.path.join(ROOT, '.github', 'workflows', 'ci.yml')
STEP = '- name: Every commit is signed off (DCO)'


def _ci():
    with open(CI, encoding='utf-8') as fh:
        return fh.read()


def _job(text, name):
    """The lines of one job under `jobs:` (up to the next job at the same indent or the end), comments dropped."""
    out, inside = [], False
    for ln in text.splitlines():
        if re.match(r'^  [A-Za-z_][\w-]*:\s*$', ln):
            inside = ln.strip() == name + ':'
            continue
        if inside and ln.strip() and not ln.lstrip().startswith('#'):
            out.append(ln)
    return out


def _script(text):
    """The `run: |` block of the DCO step, dedented."""
    lines = text.splitlines()
    at = next(i for i, ln in enumerate(lines) if ln.strip() == STEP)
    run = next(i for i in range(at, len(lines)) if lines[i].strip() == 'run: |')
    indent = len(lines[run]) - len(lines[run].lstrip()) + 2
    body = []
    for ln in lines[run + 1:]:
        if ln.strip() and len(ln) - len(ln.lstrip()) < indent:
            break
        body.append(ln[indent:])
    return '\n'.join(body).rstrip() + '\n'


def test_the_job_runs_on_pull_requests_from_forks_only_and_reads_only():
    job = _job(_ci(), 'dco')
    assert job, 'ci.yml has no dco job'
    assert job[0].strip() == ("if: github.event_name == 'pull_request' && "
                              "github.event.pull_request.head.repo.full_name != github.repository")
    perms = [ln.strip() for ln in job[job.index('    permissions:') + 1:] if ln.startswith('      ')][:1]
    assert perms == ['contents: read'] and not any('write' in ln for ln in job)
    uses = [ln.split('uses:', 1)[1].split('#')[0].strip() for ln in job if 'uses:' in ln]
    assert uses and all(re.fullmatch(r'[\w.-]+/[\w.-]+@[0-9a-f]{40}', u) for u in uses), uses
    assert 'persist-credentials: false' in '\n'.join(job)
    assert not re.search(r'\$\{\{\s*secrets', '\n'.join(job))


def test_one_run_per_head_push_on_main_only():
    """Lead 39: a newer run of the same pull request or branch cancels the older one; `push` runs on main only (each
    other branch of ours has a pull request whose run checks the same head)."""
    text = re.sub(r'^ +#.*\n', '', _ci(), flags=re.M)
    assert ('\non:\n  push:\n    branches: [main]\n'
            '  pull_request:\n    types: [opened, synchronize, reopened, edited]\n\n') in text
    # lead 39 (F7): only pull request runs are cancelled; a run of a push to main always finishes
    assert re.search(r'^concurrency:\n  group: .*\n'
                     r"  cancel-in-progress: \$\{\{ github\.event_name == 'pull_request' \}\}\n", text, re.M)
    assert 'cancel-in-progress: true' not in text


def _value(expression, github):
    """One expression of the workflow over a made-up `github` context: && || ! == != and paths, a missing one is None."""
    def path(m):
        at = github
        for part in m.group(1).split('.'):
            at = at.get(part) if isinstance(at, dict) else None
        return ' %r ' % (at,)
    code = re.sub(r'\bgithub\.([\w.]+)', path, expression)
    code = re.sub(r'!(?!=)', ' not ', code.replace('&&', ' and ').replace('||', ' or '))
    return eval(code, {'__builtins__': {}})       # noqa: S307 - our own file, no names


def _event(action=None, **changes):
    if action is None:
        return {'workflow': 'ci', 'ref': 'refs/heads/main', 'event': {}}
    event = {'action': action, 'pull_request': {'number': 7}}
    return {'workflow': 'ci', 'ref': 'refs/pull/7/merge', 'event': {**event, **({'changes': changes} if action == 'edited' else {})}}


BASE = {'ref': {'from': 'train/1'}, 'sha': {'from': 'a' * 40}}
TITLE = {'from': 'old title'}


@pytest.mark.parametrize('github, runs, group', [
    (_event(), True, 'ci-refs/heads/main'),                                 # a push to main
    (_event('opened'), True, 'ci-7'),
    (_event('synchronize'), True, 'ci-7'),
    (_event('reopened'), True, 'ci-7'),
    (_event('edited', base=BASE), True, 'ci-7'),                            # checked again, the run for the old base ends
    (_event('edited', base=BASE, title=TITLE), True, 'ci-7'),
    (_event('edited', title=TITLE), False, 'ci-7-text'),                    # no suite, and the running one goes on
    (_event('edited', body=TITLE), False, 'ci-7-text'),
])
def test_a_changed_base_is_checked_again_and_a_changed_text_is_not(github, runs, group):
    text = _ci()
    condition = next(ln for ln in _job(text, 'gates') if ln.startswith('    if: ')).split('if: ', 1)[1]
    assert bool(_value(condition, github)) is runs
    line = re.search(r'^concurrency:\n(?: +#.*\n)*  group: (.*)\n', text, re.M).group(1)
    assert re.sub(r'\$\{\{(.*?)\}\}', lambda m: str(_value(m.group(1).strip(), github)), line) == group


def test_every_action_of_the_gates_job_is_pinned_by_a_commit_sha_with_its_tag():
    """Lead 39 (F6): a moved tag of a third-party action cannot change what the gates job runs."""
    job = _job(_ci(), 'gates')
    assert job, 'ci.yml has no gates job'
    uses = [ln.split('uses:', 1)[1].strip() for ln in job if 'uses:' in ln]
    assert len(uses) == 3, uses
    for u in uses:
        assert re.fullmatch(r'[\w.-]+/[\w.-]+@[0-9a-f]{40}  # v\d+(?:\.\d+)*', u), u


def test_the_error_names_the_commit_and_points_to_contributing():
    script = _script(_ci())
    assert 'git rev-list --no-merges "$HEAD_SHA" "^$BASE_SHA"' in script
    assert '::error::' in script and '$GUIDE' in script and 'exit 1' in script
    assert re.search(r'GUIDE: .*/CONTRIBUTING\.md#license-of-contributions$', _ci(), re.M)
    with open(os.path.join(ROOT, 'CONTRIBUTING.md'), encoding='utf-8') as fh:
        contributing = fh.read()
    assert '## License of contributions' in contributing and 'git commit -s' in contributing
    assert 'Developer Certificate of Origin' in contributing and '`dco` check of CI' in contributing


def _bash():
    bash = shutil.which('bash')
    if not bash or not shutil.which('git'):
        return None
    if os.name == 'nt' and os.path.normcase(bash).endswith(os.path.normcase(r'system32\bash.exe')):
        return None             # WSL's bash, not Git's: another file system and another git
    return bash


@pytest.fixture
def repo(tmp_path):
    bash = _bash()
    if bash is None:
        pytest.skip('needs git and bash')
    empty = tmp_path / 'gitconfig'
    empty.write_text('', encoding='utf-8')
    env = dict(os.environ, GIT_CONFIG_GLOBAL=str(empty), GIT_CONFIG_NOSYSTEM='1', GIT_AUTHOR_NAME='Tester',
               GIT_AUTHOR_EMAIL='tester@example.invalid', GIT_COMMITTER_NAME='Tester',
               GIT_COMMITTER_EMAIL='tester@example.invalid')
    work = tmp_path / 'repo'
    work.mkdir()

    def git(*args):
        return subprocess.run(['git', *args], cwd=work, env=env, capture_output=True, text=True,
                              check=True).stdout.strip()

    def commit(name, signed=True):
        (work / name).write_text(name, encoding='utf-8')
        git('add', name)
        git('commit', '-q', '-m', 'add ' + name, *(['-s'] if signed else []))
        return git('rev-parse', 'HEAD')

    def run(base, head):
        script = tmp_path / 'dco.sh'
        script.write_text(_script(_ci()), encoding='utf-8', newline='\n')
        p = subprocess.run([bash, str(script)], cwd=work, capture_output=True, text=True, timeout=120,
                           env=dict(env, BASE_SHA=base, HEAD_SHA=head, GUIDE='https://example.invalid/CONTRIBUTING.md'))
        return p.returncode, p.stdout + p.stderr

    git('init', '-q', '-b', 'main')
    return git, commit, run


def test_signed_commits_pass_and_an_unsigned_merge_commit_is_not_asked(repo):
    git, commit, run = repo
    base = commit('base.txt')
    git('checkout', '-q', '-b', 'side')
    commit('side.txt')
    git('checkout', '-q', 'main')
    commit('main.txt')
    git('merge', '-q', '--no-ff', '--no-edit', 'side')        # a merge commit without a sign-off
    head = git('rev-parse', 'HEAD')
    assert 'Signed-off-by' not in git('log', '-1', '--format=%B')
    code, out = run(base, head)
    assert code == 0, out
    assert 'Every commit of this pull request is signed off.' in out


def test_one_unsigned_commit_fails_by_name_with_the_guide(repo):
    git, commit, run = repo
    base = commit('base.txt')
    commit('good.txt')
    bad = commit('bad.txt', signed=False)
    commit('after.txt')
    code, out = run(base, git('rev-parse', 'HEAD'))
    assert code == 1, out
    errors = [ln for ln in out.splitlines() if ln.startswith('::error::')]
    assert len(errors) == 1 and errors[0].startswith('::error::Commit %s by Tester: add bad.txt' % bad[:7]), out
    assert 'git commit -s' in out and 'git rebase --signoff %s' % base in out
    assert 'https://example.invalid/CONTRIBUTING.md' in out


def test_a_signed_off_word_in_the_body_is_not_a_sign_off(repo):
    git, commit, run = repo
    base = commit('base.txt')
    commit('x.txt', signed=False)
    git('commit', '-q', '--amend', '-m', 'add x.txt\n\nNot Signed-off-by: anyone <a@example.invalid>')
    code, out = run(base, git('rev-parse', 'HEAD'))
    assert code == 1, out
