"""The Mac app is not shipped without the pinned goggles-side relay (review 18.12 item 7).

macos.yml's `app` job: the relay step is required (test_mac_relay_ndk.py), check_app.sh runs check_relay.sh on the
app from the zip before the signature check, and a negative control proves that check names a changed or missing
relay. Text checks of the workflow and the scripts; check_relay.sh itself is run with bash (Git Bash on Windows) on a
fake app folder. check_app.sh as a whole needs macOS (PlistBuddy, codesign) and runs only in the macOS CI."""
import hashlib
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / '.github' / 'workflows' / 'macos.yml'
SCRIPTS = ROOT / 'mac-app' / 'scripts'
CHECK_APP = SCRIPTS / 'check_app.sh'
CHECK_RELAY = SCRIPTS / 'check_relay.sh'
BUILD_APP = SCRIPTS / 'build_app.sh'
LAYOUT = '"$RES/upstream/tools/goggles-recv/lvrelay/dist/ggl_lvrelay"'
PIN_SED = '''sed -n "s/^RELAY_SHA256 = '\\([0-9a-f]\\{64\\}\\)'.*/\\1/p"'''
NEG_STEP = 'Negative control - the check fails on an app whose goggles-side relay is changed or missing'


def _code(text):
    return '\n'.join(ln.split('#', 1)[0].rstrip() for ln in text.splitlines() if not ln.lstrip().startswith('#'))


def _app_job():
    text = WORKFLOW.read_text(encoding='utf-8')
    m = re.search(r'^  app:\n.*?(?=^  \w[\w-]*:\n|\Z)', text, re.M | re.S)
    assert m, 'no app job in macos.yml'
    return m.group(0)


def _steps(job):
    return re.findall(r'^      - name: (.*)$', job, re.M)


def _step(job, name):
    m = re.search(r'^      - name: ' + re.escape(name) + r'\n.*?(?=^      - name: |\Z)', job, re.M | re.S)
    assert m, name
    return m.group(0)


def _dies(script):
    return ['ERROR: ' + msg for msg in re.findall(r'\bdie "([^"]*)"', script.read_text(encoding='utf-8'))]


def test_the_app_job_cannot_go_green_past_the_relay():
    job = _app_job()
    assert 'continue-on-error' not in job
    names = _steps(job)
    relay = next(i for i, n in enumerate(names) if n.startswith('Goggles-side relay'))
    order = [relay, names.index('Build'), names.index('Check the app from the zip'), names.index(NEG_STEP)]
    assert order == sorted(order), names
    check = _step(job, 'Check the app from the zip')
    assert 'mac-app/scripts/check_app.sh "build/unzipped/Shramko Goggles Link.app"' in check
    assert '||' not in _code(check)


def test_check_app_runs_the_relay_check_before_the_signature_check():
    lines = _code(CHECK_APP.read_text(encoding='utf-8')).splitlines()
    assert 'RES="$APP/Contents/Resources"' in lines
    call = lines.index('bash "$HERE/check_relay.sh" "$RES" || exit 1')
    sign = next(i for i, ln in enumerate(lines) if ln.startswith('codesign --verify --deep --strict "$APP"'))
    assert call < sign


def test_check_relay_reads_the_layout_build_app_copies_to_and_compares_with_the_pin():
    relay = _code(CHECK_RELAY.read_text(encoding='utf-8'))
    build = _code(BUILD_APP.read_text(encoding='utf-8'))
    assert 'set -euo pipefail' in relay
    assert 'RELAY=' + LAYOUT in relay.splitlines()
    assert 'cp "$RELAY" ' + LAYOUT in build and 'RES="$APP/Contents/Resources"' in build
    assert 'SOURCE="$RES/upstream/gui/recv/source.py"' in relay
    assert 'rsync -a --exclude \'__pycache__\' "$CORE/gui/recv" "$RES/upstream/gui/"' in build
    assert 'PIN="$(' + PIN_SED + ' "$SOURCE")"' in relay and PIN_SED in build
    assert '[[ "$PIN" =~ ^[0-9a-f]{64}$ ]] || die ' in relay
    assert '[ -f "$RELAY" ] || die ' in relay
    assert 'GOT="$(shasum -a 256 "$RELAY" | cut -d\' \' -f1)"' in relay
    assert '[ "$GOT" = "$PIN" ] || die ' in relay


def test_build_app_still_builds_without_the_relay_but_says_it_is_not_shippable():
    build = BUILD_APP.read_text(encoding='utf-8')
    warnings = re.findall(r'echo "WARNING: (?:[^\n]*\\\n)*[^\n]*', build)
    relay = [w for w in warnings if 'relay' in w or 'ggl_lvrelay' in w]
    assert len(relay) == 2, relay
    for w in relay:
        assert 'NOT shippable' in w and 'check_app.sh will refuse it' in w, w
        assert 'die' not in w and 'exit' not in w


def test_negative_control_proves_the_relay_check_by_its_message():
    step = _step(_app_job(), NEG_STEP)
    code = _code(step)
    assert 'ditto build/unzipped build/neg-relay' in code
    assert 'NEGRELAY="$NEGAPP/Contents/Resources/upstream/tools/goggles-recv/lvrelay/dist/ggl_lvrelay"' in code
    assert "printf 'x' >> \"$NEGRELAY\"" in code and 'rm "$NEGRELAY"' in code
    runs = re.findall(r'if mac-app/scripts/check_app\.sh "\$NEGAPP" "\$VER" "\$ARCH" > neg-relay\.log 2>&1; then\n'
                      r'\s*echo "NEG BAD: [^"]*"; exit 1\n\s*fi\n', code)
    assert len(runs) == 2, code
    greps = re.findall(r"grep -q '\^([^']*)' neg-relay\.log \\\n\s*\|\| \{ cat neg-relay\.log; "
                       r'echo "NEG BAD: failed for another reason"; exit 1; \}', code)
    assert len(greps) == 2, code
    dies = _dies(CHECK_RELAY)
    for pattern in greps:
        assert 'relay' in pattern and any(d.startswith(pattern) for d in dies), (pattern, dies)


# check_relay.sh run on a fake app folder (the name has spaces, as the real one).

def _bash():
    if os.name != 'nt':
        return shutil.which('bash')
    git = shutil.which('git')
    for cand in ([Path(git).resolve().parents[1] / 'bin' / 'bash.exe'] if git else []) + [
            Path(r'C:\Program Files\Git\bin\bash.exe')]:
        if cand.is_file():
            return str(cand)
    return None  # not WSL's bash.exe: it does not see Windows paths the same way


BASH = _bash()


def _has_tools():
    if not BASH:
        return False
    done = subprocess.run([BASH, '-c', 'command -v sed && command -v cut && { command -v sha256sum || command -v shasum; }'],
                          capture_output=True, text=True, timeout=60)
    return done.returncode == 0


pytestmark_bash = pytest.mark.skipif(not _has_tools(), reason='no bash with sed, cut and sha256sum or shasum here')

RELAY = b'\x7fELF fake relay\n'


def _fake_res(tmp_path, relay=RELAY, source=None):
    res = tmp_path / 'Shramko Goggles Link.app' / 'Contents' / 'Resources'
    recv = res / 'upstream' / 'gui' / 'recv'
    recv.mkdir(parents=True)
    if source is None:
        source = "import os\n\nRELAY_SHA256 = '%s'  # the pin\n" % hashlib.sha256(RELAY).hexdigest()
    if source is not False:
        (recv / 'source.py').write_bytes(source.encode('utf-8'))
    if relay is not None:
        dist = res / 'upstream' / 'tools' / 'goggles-recv' / 'lvrelay' / 'dist'
        dist.mkdir(parents=True)
        (dist / 'ggl_lvrelay').write_bytes(relay)
    return res


def _run(res):
    done = subprocess.run([BASH, CHECK_RELAY.as_posix(), res.as_posix()], capture_output=True, timeout=60)
    return done.returncode, done.stdout.decode('utf-8'), done.stderr.decode('utf-8')


@pytestmark_bash
def test_check_relay_passes_on_the_pinned_relay(tmp_path):
    code, out, err = _run(_fake_res(tmp_path))
    assert (code, err) == (0, '')
    assert out == 'ok  goggles-side relay in the app is the pinned build (sha256 %s)\n' % hashlib.sha256(RELAY).hexdigest()


@pytest.mark.parametrize('case, expect', [
    ('missing', 'ERROR: goggles-side relay: no ggl_lvrelay in the app; it is not shippable without it'),
    ('wrong', 'ERROR: goggles-side relay: ggl_lvrelay in the app is not the pinned build (sha256 '),
    ('empty', 'ERROR: goggles-side relay: ggl_lvrelay in the app is not the pinned build (sha256 '),
    ('no pin', 'ERROR: goggles-side relay: no RELAY_SHA256 pin (64 hex)'),
    ('short pin', 'ERROR: goggles-side relay: no RELAY_SHA256 pin (64 hex)'),
    ('two pins', 'ERROR: goggles-side relay: no RELAY_SHA256 pin (64 hex)'),
    ('no source', 'ERROR: goggles-side relay: no gui/recv/source.py in the app'),
])
@pytestmark_bash
def test_check_relay_fails_with_one_line_naming_the_relay(tmp_path, case, expect):
    pin = hashlib.sha256(RELAY).hexdigest()
    res = _fake_res(tmp_path, **{
        'missing': {'relay': None},
        'wrong': {'relay': RELAY + b'x'},
        'empty': {'relay': b''},
        'no pin': {'source': 'RELAY_PATH = 1\n'},
        'short pin': {'source': "RELAY_SHA256 = '%s'\n" % pin[:63]},
        'two pins': {'source': "RELAY_SHA256 = '%s'\nRELAY_SHA256 = '%s'\n" % (pin, pin)},
        'no source': {'source': False},
    }[case])
    code, out, err = _run(res)
    assert code == 1 and out == '', (code, out, err)
    assert err.startswith(expect) and err.count('\n') == 1, err


# check_relay.sh with only the tools named here on PATH (CI's Windows runner has sha256sum but no shasum, 18.12).

def _tool_dir(tmp_path, tools):
    """A folder with one wrapper per tool that runs the real one by its absolute path; None when one is missing."""
    found = subprocess.run([BASH, '-c', 'for t; do command -v "$t" || exit 1; done', '_'] + list(tools),
                           capture_output=True, text=True, timeout=60)
    if found.returncode != 0:
        return None
    bin_dir = tmp_path / 'only-bin'
    bin_dir.mkdir()
    for tool, real in zip(tools, found.stdout.split()):
        wrapper = bin_dir / tool
        wrapper.write_bytes(('#!/bin/sh\nexec "%s" "$@"\n' % real).encode('utf-8'))
        wrapper.chmod(0o755)
    return bin_dir


def _run_with_only(res, bin_dir):
    """check_relay.sh under the same bash, PATH = that folder alone (cd + $PWD gives bash's own form of the path)."""
    done = subprocess.run([BASH, '-c', 'cd "$1" && PATH="$PWD" && cd / && exec "$BASH" "$2" "$3"', '_',
                           bin_dir.as_posix(), CHECK_RELAY.as_posix(), res.as_posix()], capture_output=True, timeout=60)
    return done.returncode, done.stdout.decode('utf-8'), done.stderr.decode('utf-8')


@pytestmark_bash
def test_check_relay_passes_with_only_sha256sum_on_path(tmp_path):
    bin_dir = _tool_dir(tmp_path, ('sed', 'cut', 'sha256sum'))
    if bin_dir is None:
        pytest.skip('no sha256sum here (macOS has shasum only)')
    code, out, err = _run_with_only(_fake_res(tmp_path), bin_dir)
    assert (code, err) == (0, '')
    assert out == 'ok  goggles-side relay in the app is the pinned build (sha256 %s)\n' % hashlib.sha256(RELAY).hexdigest()


@pytestmark_bash
def test_check_relay_refuses_with_neither_sha256sum_nor_shasum(tmp_path):
    bin_dir = _tool_dir(tmp_path, ('sed', 'cut'))
    assert bin_dir is not None
    code, out, err = _run_with_only(_fake_res(tmp_path), bin_dir)
    assert code == 1 and out == '', (code, out, err)
    assert err == ('ERROR: goggles-side relay: no sha256sum or shasum here, so ggl_lvrelay cannot be checked against '
                   'RELAY_SHA256\n'), err


@pytestmark_bash
def test_check_relay_reads_the_pin_of_the_real_source_py(tmp_path):
    from gui.recv import source as src
    res = _fake_res(tmp_path, source=(ROOT / 'gui' / 'recv' / 'source.py').read_text(encoding='utf-8'))
    code, _out, err = _run(res)
    got = hashlib.sha256(RELAY).hexdigest()
    assert code == 1
    assert err == ('ERROR: goggles-side relay: ggl_lvrelay in the app is not the pinned build (sha256 %s, '
                   'RELAY_SHA256 %s)\n' % (got, src.RELAY_SHA256))
