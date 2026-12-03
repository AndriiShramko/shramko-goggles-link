"""Loader, pin and frozen build of the Goggles 2 path (lane t4-c, stage S5; D7, D8, D13).

Fakes only: every test builds its own tmp `goggles_bridge` package (whose `__init__` puts a marker module into
sys.modules when it runs) and its own manifest of it, plus a fake PyUSB in a separate tmp folder. The real
goggles-bridge checkout is never read or imported here; the shipped manifest is only parsed as text.

- frozen (`_paths.frozen()` True): FROZEN_TEXT, nothing imported, the environment override ignored;
- one changed byte, one extra .py (also in a subfolder), one missing file: refused before any import;
- CRLF line ends are read as LF; __pycache__ is skipped and never run;
- adversary test 11: a `usb/` in the upstream folder does not shadow PyUSB, sys.path is unchanged;
- no user text of a frozen build says powershell.
"""
import hashlib
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'orchestrator'))
sys.path.insert(0, str(ROOT))

import bridge_goggles2 as bridge  # noqa: E402

MARK = 't4c_loader_marker'               # set by the tmp goggles_bridge/__init__.py when it runs
USB_MARK = 't4c_shadow_usb_marker'       # set by the tmp root's usb/__init__.py when it runs

PACKAGE = {
    'goggles_bridge/__init__.py': 'import sys\nsys.modules[%r] = sys\n' % MARK,
    'goggles_bridge/engine.py': 'from .session import ControlSession\nMAX_FRAME_BYTES = 56000\n',
    'goggles_bridge/session.py': 'class ControlSession:\n    pass\n',
    'goggles_bridge/usb_transport.py': 'import usb.core\nUSB_CORE = usb.core\n',
    'goggles_bridge/app/__init__.py': '',
}


def write_tree(base, files):
    for name, text in files.items():
        p = Path(base, name)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text.encode() if isinstance(text, str) else text)


def make_manifest(path, files):
    lines = ['# test manifest'] + ['%s  %s' % (hashlib.sha256(t.encode()).hexdigest(), n) for n, t in files.items()]
    Path(path).write_text('\n'.join(lines) + '\n', encoding='ascii')
    return Path(path)


@pytest.fixture
def env(tmp_path, monkeypatch):
    """A tmp upstream root with its manifest, a fake PyUSB on sys.path, clean module and finder state."""
    root = tmp_path / 'upstream'
    write_tree(root, PACKAGE)
    write_tree(root, {'usb/__init__.py': 'import sys\nsys.modules[%r] = sys\n' % USB_MARK,
                      'usb/core.py': '', 'usb/util.py': '', 'usb/backend/__init__.py': '',
                      'usb/backend/libusb0.py': ''})
    site = tmp_path / 'site'
    write_tree(site, {'usb/__init__.py': '', 'usb/core.py': '', 'usb/util.py': '', 'usb/backend/__init__.py': '',
                      'usb/backend/libusb0.py': ''})
    for name in list(sys.modules):
        if name.split('.')[0] in ('usb', 'goggles_bridge', MARK, USB_MARK):
            monkeypatch.delitem(sys.modules, name)
    monkeypatch.syspath_prepend(str(site))
    monkeypatch.setattr(sys, 'meta_path', list(sys.meta_path))
    monkeypatch.delenv(bridge.UPSTREAM_ENV, raising=False)
    yield {'root': root, 'site': site, 'manifest': make_manifest(tmp_path / 'm.sha256', PACKAGE)}
    for name in list(sys.modules):
        if name.split('.')[0] in ('usb', 'goggles_bridge', MARK, USB_MARK):
            del sys.modules[name]


def frozen(monkeypatch):
    monkeypatch.setattr(bridge._paths, 'frozen', lambda: True)


def refused(env, **kw):
    with pytest.raises(bridge.BridgeError) as e:
        bridge.load_upstream(env['root'], manifest=env['manifest'], **kw)
    assert MARK not in sys.modules, 'goggles_bridge ran before the refusal'
    assert not any(n == 'goggles_bridge' or n.startswith('goggles_bridge.') for n in sys.modules)
    return str(e.value)


# ---- a source run of the pinned files ---------------------------------------------------------

def test_checked_package_loads_without_touching_sys_path(env):
    before = list(sys.path)
    up = bridge.load_upstream(env['root'], manifest=env['manifest'])
    assert sys.path == before
    assert up.engine.MAX_FRAME_BYTES == 56000 and MARK in sys.modules
    assert Path(up.engine.__file__) == env['root'] / 'goggles_bridge' / 'engine.py'
    assert not list(env['root'].rglob('__pycache__'))          # no bytecode written


def test_adversary_11_usb_in_upstream_folder_does_not_shadow_pyusb(env):
    before = list(sys.path)
    up = bridge.load_upstream(env['root'], manifest=env['manifest'])
    import usb.core
    assert USB_MARK not in sys.modules
    assert not Path(usb.__file__).resolve().is_relative_to(env['root'].resolve())
    assert Path(usb.__file__).resolve().is_relative_to(env['site'].resolve())
    assert up.usb.USB_CORE is usb.core
    assert sys.path == before


def test_usb_found_inside_the_upstream_folder_refuses_before_import(env, monkeypatch):
    monkeypatch.syspath_prepend(str(env['root']))
    assert 'would replace PyUSB' in refused(env)
    assert USB_MARK not in sys.modules


def test_missing_pyusb_refuses(env, monkeypatch):
    monkeypatch.setattr(sys, 'path', [p for p in sys.path if not Path(p or '.', 'usb').exists()])
    assert 'PyUSB is missing' in refused(env)


def test_crlf_checkout_is_the_same_files(env):
    for name, text in PACKAGE.items():
        (env['root'] / name).write_bytes(text.replace('\n', '\r\n').encode())
    assert bridge.load_upstream(env['root'], manifest=env['manifest']).engine.MAX_FRAME_BYTES == 56000


def test_pycache_is_skipped_and_never_run(env):
    cache = env['root'] / 'goggles_bridge' / '__pycache__'
    cache.mkdir()
    (cache / ('engine.%s.pyc' % sys.implementation.cache_tag)).write_bytes(b'not bytecode at all')
    assert bridge.load_upstream(env['root'], manifest=env['manifest']).engine.MAX_FRAME_BYTES == 56000


def test_unknown_submodule_is_not_found_elsewhere(env):
    bridge.load_upstream(env['root'], manifest=env['manifest'])
    with pytest.raises(ModuleNotFoundError):
        __import__('goggles_bridge.not_there')


# ---- the pin: one byte, one file ----------------------------------------------------------------

def test_one_changed_byte_refuses_before_import(env):
    p = env['root'] / 'goggles_bridge' / 'session.py'
    data = bytearray(p.read_bytes())
    data[0] ^= 0x01
    p.write_bytes(bytes(data))
    text = refused(env)
    assert 'changed: goggles_bridge/session.py' in text and 'Nothing was imported' in text


def test_one_extra_py_refuses_before_import(env):
    write_tree(env['root'], {'goggles_bridge/evil.py': 'x = 1\n'})
    assert 'extra: goggles_bridge/evil.py' in refused(env)


def test_one_extra_py_in_a_subfolder_refuses(env):
    write_tree(env['root'], {'goggles_bridge/app/usb.py': 'x = 1\n'})
    assert 'extra: goggles_bridge/app/usb.py' in refused(env)


def test_one_missing_file_refuses(env):
    (env['root'] / 'goggles_bridge' / 'app' / '__init__.py').unlink()
    assert 'missing: goggles_bridge/app/__init__.py' in refused(env)


def test_engine_with_another_frame_limit_refuses(env, tmp_path):
    files = dict(PACKAGE, **{'goggles_bridge/engine.py': 'MAX_FRAME_BYTES = 65000\n'})
    write_tree(env['root'], files)
    with pytest.raises(bridge.BridgeError, match='65000'):
        bridge.load_upstream(env['root'], manifest=make_manifest(tmp_path / 'm2.sha256', files))


def test_default_manifest_is_the_pinned_commit():
    text = bridge.MANIFEST.read_text(encoding='ascii')
    assert bridge.PINNED_COMMIT in text.splitlines()[0]
    m = bridge.read_manifest()
    assert len(m) == 21 and all(len(d) == 64 for d in m.values())
    assert {'goggles_bridge/engine.py', 'goggles_bridge/session.py', 'goggles_bridge/usb_transport.py'} <= set(m)
    assert all(n.startswith('goggles_bridge/') for n in m)


# ---- frozen build (D7, D8) ------------------------------------------------------------------------

def test_frozen_refuses_and_imports_nothing(env, monkeypatch):
    frozen(monkeypatch)
    monkeypatch.setenv(bridge.UPSTREAM_ENV, str(env['root']))
    with pytest.raises(bridge.BridgeError) as e:
        bridge.load_upstream(manifest=env['manifest'])
    assert 'not available in this build' in str(e.value)
    assert MARK not in sys.modules and 'usb' not in sys.modules
    with pytest.raises(bridge.BridgeError, match='not available in this build'):
        bridge.load_upstream(env['root'], manifest=env['manifest'])
    assert MARK not in sys.modules and 'usb' not in sys.modules


def test_frozen_run_bridge_stops_before_anything(env, monkeypatch):
    frozen(monkeypatch)
    calls = []
    with pytest.raises(bridge.BridgeError, match='not available in this build'):
        bridge.run_bridge({'bus_name': 'x', 'port': 'y'}, [], calls.append, calls.append,
                          pnp=lambda: calls.append('pnp') or [], transport=lambda dll: calls.append('open'))
    assert calls == [] and MARK not in sys.modules


def test_environment_override_ignored_when_frozen(env, monkeypatch):
    monkeypatch.setenv(bridge.UPSTREAM_ENV, str(env['root']))
    assert bridge.upstream_root() == env['root']
    frozen(monkeypatch)
    assert bridge.upstream_root() == bridge.UPSTREAM_DIR
    assert bridge.upstream_commit() == ''


def test_frozen_user_text_has_no_powershell(env, monkeypatch):
    frozen(monkeypatch)
    monkeypatch.setenv(bridge.UPSTREAM_ENV, str(env['root'] / 'missing'))
    texts = [bridge.FROZEN_TEXT, bridge.EXPERIMENTAL_NOTICE]
    with pytest.raises(bridge.BridgeError) as e:
        bridge.load_upstream()
    texts.append(str(e.value))
    lines = bridge.selfcheck_lines({'code': None, 'verdict': 'bridge layout', 'nodes': []})
    assert lines and 'not available in this build' in lines[-1]
    texts += lines
    assert not [t for t in texts if 'powershell' in t.lower() or 'fetch_upstreams' in t]
