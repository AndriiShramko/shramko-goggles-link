"""The installer spec's goggles-recv relay block, run on its own over a tmp tree (lane 181-recv).

The build stops unless tools/goggles-recv/lvrelay/dist/ggl_lvrelay has the SHA-256 pinned as RELAY_SHA256 in
gui/recv/source.py; the pinned file goes into ANALOG_DATAS under goggles-recv/. The block is separate from the
goggles-bridge block, so the bridge tests need no relay build. PyInstaller is not run; nothing reaches the goggles.
"""
import hashlib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / 'packaging' / 'ShramkoGogglesLink-Setup.spec'
BEGIN = '# --- goggles-recv relay (begin) ---'
END = '# --- goggles-recv relay (end) ---'
RELAY_BYTES = b'\x7fELF fake relay for the spec test\n'


def _block(text, begin, end):
    return text[text.index(begin):text.index(end)]


def run_relay_block(root):
    text = SPEC.read_text(encoding='utf-8')
    scope = {'ROOT': str(root), 'ANALOG_DATAS': []}
    exec(compile(_block(text, BEGIN, END), str(SPEC), 'exec'), scope)  # noqa: S102 - our own spec, the relay block only
    return scope


def make_tree(tmp_path, relay=None, pin=None):
    (tmp_path / 'gui' / 'recv').mkdir(parents=True)
    pin = pin or hashlib.sha256(RELAY_BYTES).hexdigest()
    (tmp_path / 'gui' / 'recv' / 'source.py').write_text(
        '"""fake"""\nRELAY_COMMAND = \'x\'\nRELAY_SHA256 = \'%s\'\n' % pin, encoding='utf-8', newline='\n')
    dist = tmp_path / 'tools' / 'goggles-recv' / 'lvrelay' / 'dist'
    dist.mkdir(parents=True)
    if relay is not None:
        (dist / 'ggl_lvrelay').write_bytes(relay)
    return dist / 'ggl_lvrelay'


def test_pinned_relay_goes_into_the_datas_under_goggles_recv(tmp_path):
    path = make_tree(tmp_path, relay=RELAY_BYTES)
    scope = run_relay_block(tmp_path)
    assert scope['ANALOG_DATAS'] == [(str(path), 'goggles-recv')]


def test_relay_with_other_bytes_stops_the_build_and_names_build_sh(tmp_path):
    make_tree(tmp_path, relay=RELAY_BYTES + b'changed')
    with pytest.raises(SystemExit) as e:
        run_relay_block(tmp_path)
    assert 'not the pinned build' in str(e.value)
    assert 'bash tools/goggles-recv/lvrelay/build.sh' in str(e.value)


def test_missing_relay_stops_the_build(tmp_path):
    make_tree(tmp_path, relay=None)
    with pytest.raises(SystemExit) as e:
        run_relay_block(tmp_path)
    assert 'ggl_lvrelay is missing' in str(e.value)


def test_relay_block_is_its_own_and_sits_between_the_bridge_block_and_analysis():
    text = SPEC.read_text(encoding='utf-8')
    bridge = _block(text, '# --- goggles-bridge (begin) ---', '# --- goggles-bridge (end) ---')
    assert 'lvrelay' not in bridge and 'RELAY_SHA256' not in bridge
    assert text.count(BEGIN) == 1 and text.count(END) == 1
    relay_at = text.index(BEGIN)
    assert text.index('ANALOG_DATAS = [') < text.index('# --- goggles-bridge (end) ---') < relay_at
    assert text.index(END) < text.index('a = Analysis(')
    assert 'datas=ANALOG_DATAS + [' in text[text.index('a = Analysis('):]
