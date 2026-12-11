"""Issue #7 (Timon-sys, koderkolyok): on a cp852 German/Hungarian console the N3 host-IP step
crashed / silently failed. orchestrator/n3_adb.ensure_host_ip() read the PowerShell output with
text=True and no encoding, so the locale decoder raised on bytes it could not decode before the
plain-ASCII RESULT= line was ever read, and the except swallowed it (host address never set).

The fix reads the output as bytes and decodes with errors='replace'. Here subprocess.run is faked
so nothing touches PowerShell, the network or a device.

conftest.py has an autouse fixture that stubs ensure_host_ip out of every test (no real PowerShell);
we capture the real function at import time and restore it for this test only.
"""
import sys
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import n3_adb  # noqa: E402

_REAL_ENSURE_HOST_IP = n3_adb.ensure_host_ip   # before conftest's autouse stub replaces it per-test

# 0xE9 ('e'-acute in cp852/latin1) followed by a newline is NOT valid UTF-8, so a strict text-mode
# decode (the old text=True path) raises UnicodeDecodeError on it; errors='replace' does not.
_CP852_BAD = b'Figyelmeztet\xe9s a halozati adapterrol\nRESULT=SET\n'


def _fake_powershell(canned):
    """Stand in for subprocess.run. Bytes mode (the fixed call) returns the raw bytes; text mode (the
    old text=True call) decodes strictly like real subprocess, so it raises on the undecodable bytes."""
    def run(cmd, capture_output=False, text=False, encoding=None, errors=None, timeout=None, **kw):
        if text or encoding or kw.get('universal_newlines'):
            decoded = canned.decode(encoding or 'utf-8', errors or 'strict')   # strict -> raises
            return types.SimpleNamespace(stdout=decoded, stderr='', returncode=0)
        return types.SimpleNamespace(stdout=canned, stderr=b'', returncode=0)
    return run


def test_cp852_output_does_not_crash_and_result_is_parsed(monkeypatch):
    import subprocess
    monkeypatch.setattr(n3_adb, 'ensure_host_ip', _REAL_ENSURE_HOST_IP)   # undo conftest's stub
    monkeypatch.setattr(n3_adb.sys, 'platform', 'win32')
    monkeypatch.setattr(subprocess, 'run', _fake_powershell(_CP852_BAD))
    messages = []
    # Must not raise, and the plain-ASCII RESULT= line must still be read past the undecodable bytes.
    result = n3_adb.ensure_host_ip(log=messages.append)
    assert result == 'SET'
    assert not any('skipped' in m for m in messages)
