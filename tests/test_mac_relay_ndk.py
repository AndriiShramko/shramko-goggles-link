"""macOS CI: the goggles-side relay step gets NDK r26d only through the runner's sdkmanager and is required.

Text checks of .github/workflows/macos.yml and tools/goggles-recv/lvrelay/build.sh (its clang flags give the same
bytes on Windows and macOS) and of how the pin RELAY_SHA256 is read; nothing is run or downloaded."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / '.github' / 'workflows' / 'macos.yml'
BUILD_SH = ROOT / 'tools' / 'goggles-recv' / 'lvrelay' / 'build.sh'

# The actions origin/train-181's macos.yml uses (7b68aef8); the relay step adds none.
TRAIN_181_USES = {
    'actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1',
    'actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0',
    'actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9',
}


def _relay_step():
    text = WORKFLOW.read_text(encoding='utf-8')
    m = re.search(r'^      - name: Goggles-side relay.*?(?=^      - name: |\Z)', text, re.M | re.S)
    assert m, 'no relay step in macos.yml'
    return m.group(0)


def _code(step):
    return '\n'.join(ln.split('#', 1)[0].rstrip() for ln in step.splitlines())


def test_relay_step_installs_ndk_r26d_only_through_the_runners_sdkmanager():
    code = _code(_relay_step())
    assert re.search(r'^\s*SDKMANAGER="\$SDK/cmdline-tools/latest/bin/sdkmanager"$', code, re.M)
    installs = [ln.strip() for ln in code.splitlines() if '--install' in re.sub(r'echo "[^"]*"', '', ln)]
    assert installs == ['yes | "$SDKMANAGER" --install "ndk;26.3.11579264" >> sdkmanager.log 2>&1'], installs
    assert re.search(r'^\s*yes \| "\$SDKMANAGER" --licenses ', code, re.M)
    assert re.search(r'^\s*NDK="\$SDK/ndk/26\.3\.11579264"$', code, re.M)
    assert 'ls "$SDK/ndk"' in code  # the NDKs the runner has are printed first
    for other in ('curl', 'wget', 'brew', 'pip', 'http', 'uses:', 'secrets.', 'git '):
        assert other not in code, other
    assert 'ggl_lvrelay built on $ARCH: sha256 ' in code


def test_relay_step_is_required_and_fails_the_job_without_ndk_or_build():
    # Review 18.12 item 7: the Mac app is not shipped without the pinned relay, so this step may not be skipped.
    step = _relay_step()
    code = _code(step)
    assert 'continue-on-error' not in step
    assert 'never fails' not in step.lower()
    exits = re.findall(r'(?:^|[;{]|&&|\|\||\bthen|\belse)\s*exit\b[ \t]*([^\s;]*)', code, re.M)
    assert exits == ['1', '1'], exits
    # The sdkmanager runs sit between set +e and set -e (pipefail: yes ends on SIGPIPE), judged by the NDK folder.
    calls = [i for i, ln in enumerate(code.splitlines()) if '"$SDKMANAGER" --' in ln]
    lines = code.splitlines()
    plus = [i for i, ln in enumerate(lines) if ln.strip() == 'set +e']
    minus = [i for i, ln in enumerate(lines) if ln.strip() == 'set -e']
    assert calls and plus and minus and plus[0] < min(calls) and max(calls) < minus[0]
    assert re.search(r'if \[ ! -d "\$NDK" \]; then\n\s*echo "NDK r26d could not be installed[^\n]*; exit 1\n', code)
    assert re.search(r'bash tools/goggles-recv/lvrelay/build\.sh \\\n'
                     r'\s*\|\| \{ RC=\$\?; echo "build\.sh exit \$RC: [^"\n]*"; exit 1; \}\n', code)


def test_workflow_adds_no_action_beyond_train_181():
    uses = set(re.findall(r'^\s*-?\s*uses:\s*(\S+)', WORKFLOW.read_text(encoding='utf-8'), re.M))
    assert uses and uses <= TRAIN_181_USES, uses - TRAIN_181_USES


def test_build_sh_hashes_with_sha256sum_or_shasum():
    text = BUILD_SH.read_text(encoding='utf-8')
    assert 'command -v sha256sum' in text and 'shasum -a 256' in text
    assert 'matches RELAY_SHA256 in gui/recv/source.py' in text and 'exit 3' in text


def _clang_flags():
    """The flags of build.sh's one clang call (comments dropped)."""
    code = _code(BUILD_SH.read_text(encoding='utf-8'))
    calls = re.findall(r'"\$CLANG" (.*?) -o "\$OUT/ggl_lvrelay" lvrelay\.c', code)
    assert len(calls) == 1, calls
    return calls[0].split()


def test_build_sh_drops_the_compiler_ident_so_windows_and_mac_match():
    # 18.12.2026: without -fno-ident the Windows clang's own .comment string made its build differ from the Mac one
    # (same machine code); CI run 50328072604 built 2a3f7c1b... on macOS arm64 and Intel, Windows now the same.
    flags = _clang_flags()
    assert flags == ['-O2', '-s', '-fno-ident', '-Wall', '-Wextra'], flags
    source = (ROOT / 'gui' / 'recv' / 'source.py').read_text(encoding='utf-8')
    assert 'aarch64-linux-android24-clang ' + ' '.join(flags) + ';' in source  # the pin's comment names the flags


def test_relay_pin_is_read_the_same_way_by_build_sh_build_app_and_the_windows_spec():
    from gui.recv import source as src
    assert re.fullmatch(r'[0-9a-f]{64}', src.RELAY_SHA256)
    sed = '''sed -n "s/^RELAY_SHA256 = '\\([0-9a-f]\\{64\\}\\)'.*/\\1/p"'''
    assert sed in BUILD_SH.read_text(encoding='utf-8')
    assert sed in (ROOT / 'mac-app' / 'scripts' / 'build_app.sh').read_text(encoding='utf-8')
    spec = (ROOT / 'packaging' / 'ShramkoGogglesLink-Setup.spec').read_text(encoding='utf-8')
    pattern = r"^RELAY_SHA256 = '([0-9a-f]{64})'"
    assert 're.search(r"' + pattern + '", _f.read(), re.M).group(1)' in spec
    # Python form of both readers: exactly one line, and it is the pin the program checks.
    text = (ROOT / 'gui' / 'recv' / 'source.py').read_text(encoding='utf-8')
    assert re.findall(pattern, text, re.M) == [src.RELAY_SHA256]
