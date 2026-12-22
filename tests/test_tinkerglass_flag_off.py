"""Intake of #155: without --tinkerglass no tinkerglass code is imported and no tinkerglass USB is opened.

- the sender: importing eyepiece_pc, its default --transport and an Eyepiece connection load none of goggles_link,
  tg_usb, tg_wire, tinkerglass_mode (checked in a fresh interpreter, so other tests' imports do not count);
- the launcher: tinkerglass_wanted() imports tinkerglass_mode only for the flag, and main() imports it only under
  `if tg_mode` (no import of it at main()'s own level);
- --tinkerglass next to --experimental-bridge stops before anything starts.
No goggles, no USB: the Eyepiece connection goes to a listening socket on 127.0.0.1.
"""
import ast
import os
import subprocess
import sys
import types
from pathlib import Path

import pytest

import shramko_goggles_link as sl  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
TG_MODULES = ('goggles_link', 'tg_usb', 'tg_wire', 'tinkerglass_mode')

SENDER = r'''
import socket, sys
root = sys.argv[1]
sys.path[:0] = [root + '/eyepiece-pc', root + '/orchestrator', root]
import eyepiece_pc
srv = socket.socket()
srv.bind(('127.0.0.1', 0))
srv.listen(1)
args = eyepiece_pc.parse_args(['--source', 'test', '--port', str(srv.getsockname()[1])])
assert args.transport == 'eyepiece', args.transport
sock, proto = eyepiece_pc.connect_goggles(args)
assert proto is eyepiece_pc.ep, proto
sock.close()
srv.close()
print('LOADED:' + ','.join(m for m in sys.argv[2].split(',') if m in sys.modules))
'''


def test_sender_without_the_flag_loads_no_tinkerglass_code():
    env = {k: v for k, v in os.environ.items() if k != 'TG_PIPE_TCP'}
    out = subprocess.run([sys.executable, '-X', 'utf8', '-c', SENDER, str(ROOT), ','.join(TG_MODULES)],
                         capture_output=True, text=True, timeout=120, env=env, cwd=str(ROOT))
    assert out.returncode == 0, out.stderr[-2000:]
    line = [ln for ln in out.stdout.splitlines() if ln.startswith('LOADED:')][-1]
    assert line == 'LOADED:', 'tinkerglass modules loaded without --tinkerglass: %s' % line


def test_sender_transports_match_goggles_link():
    import eyepiece_pc
    import goggles_link
    assert eyepiece_pc.TRANSPORTS == goggles_link.TRANSPORTS
    assert eyepiece_pc.parse_args([]).transport == 'eyepiece'


class _Untouchable(types.ModuleType):
    def __getattr__(self, name):
        raise AssertionError('tinkerglass_mode used without --tinkerglass (%s)' % name)


def test_launcher_without_the_flag_never_touches_tinkerglass_mode(monkeypatch):
    monkeypatch.setitem(sys.modules, 'tinkerglass_mode', _Untouchable('tinkerglass_mode'))
    assert sl.tinkerglass_wanted([]) is False
    assert sl.tinkerglass_wanted(['--cli', '--once', '--goggles', 'Goggles3-X']) is False


def test_launcher_with_the_flag_asks_tinkerglass_mode(monkeypatch):
    fake = types.ModuleType('tinkerglass_mode')
    fake.wanted = lambda argv: '--tinkerglass' in argv and '--uninstall' not in argv
    monkeypatch.setitem(sys.modules, 'tinkerglass_mode', fake)
    assert sl.tinkerglass_wanted(['--cli', '--tinkerglass']) is True
    assert sl.tinkerglass_wanted(['--cli', '--tinkerglass', '--uninstall']) is False


def test_main_imports_tinkerglass_mode_only_under_the_flag():
    tree = ast.parse((ROOT / 'shramko_goggles_link.py').read_text(encoding='utf-8'))
    main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'main')
    at_top = [n.lineno for n in main.body if isinstance(n, (ast.Import, ast.ImportFrom))
              and any(a.name in TG_MODULES for a in n.names)]
    assert not at_top, 'main() imports tinkerglass code without the flag at line(s) %s' % at_top
    calls = [n for n in ast.walk(main) if isinstance(n, ast.Call) and getattr(n.func, 'id', '') == 'tinkerglass_wanted']
    assert calls, 'main() decides the mode without tinkerglass_wanted()'


def test_tinkerglass_with_the_bridge_flag_starts_nothing(monkeypatch):
    monkeypatch.setattr(sl, 'window_start', lambda argv: False)
    monkeypatch.setattr(sl, 'cli_console', lambda: None)
    monkeypatch.setattr(sl, 'start_log', lambda: None)

    def past_the_check(argv):            # the next step of main(): reaching it means the pair was not refused
        raise AssertionError('--tinkerglass with --experimental-bridge went past the check')
    monkeypatch.setattr(sl, 'stream_options', past_the_check)
    with pytest.raises(SystemExit) as e:
        sl.main(['--cli', '--tinkerglass', '--experimental-bridge'])
    assert 'cannot be combined' in str(e.value) and 'nothing was started' in str(e.value)
