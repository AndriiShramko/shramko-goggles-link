"""lane 181-recv: gui/recv/netsetup.py with PowerShell, WMI and the elevation prompt faked. The adapter is chosen only
by USB identity; one elevated run; ok / cancelled / failed with the reason. Nothing here runs PowerShell."""
import json
import os
import re
import sys
from pathlib import Path

import pytest

from gui.recv import netsetup

ROOT = Path(__file__).resolve().parent.parent
windows_only = pytest.mark.skipif(os.name != 'nt', reason='the network step is a Windows path')


def adapter(*ips):
    return {'guid': 'G', 'code': 0, 'ips': [{'ip': ip, 'prefix': prefix} for ip, prefix in ips]}


@pytest.mark.parametrize('found, state', [
    (None, 'unknown'),
    ([], 'no_adapter'),
    ([adapter(('169.254.10.3', 16))], 'needs_setup'),
    ([adapter()], 'needs_setup'),
    ([adapter(('192.168.60.1', 24))], 'ready'),
    ([adapter(('169.254.1.1', 16), ('192.168.60.23', 24))], 'ready'),       # handed out by the goggles' DHCP
    ([adapter(('192.168.60.1', 16))], 'needs_setup'),                       # not the /24 the stream uses
    ([adapter(('169.254.1.1', 16)), adapter()], 'several'),
    ([adapter(), adapter(('192.168.60.1', 24))], 'ready'),
])
def test_the_adapter_state(found, state):
    assert netsetup.classify(found) == state


def test_the_list_is_read_by_usb_identity_and_survives_powershells_shapes(monkeypatch):
    scripts = []

    def fake(script, timeout=25):
        scripts.append(script)
        return json.dumps({'guid': 'X', 'code': 0, 'ips': {'ip': '192.168.60.1', 'prefix': 24}})   # one, unwrapped
    monkeypatch.setattr(netsetup, 'run_powershell', fake)
    assert netsetup.classify(netsetup.adapters()) == 'ready'
    assert netsetup.USB_MATCH in scripts[0] and 'Win32_NetworkAdapter' in scripts[0]
    for bad in ('', 'not json', '"text"'):
        monkeypatch.setattr(netsetup, 'run_powershell', lambda s, timeout=25, b=bad: b)
        assert netsetup.adapters() in ([], None)

    def broken(script, timeout=25):
        raise OSError('PowerShell exit code 1')
    monkeypatch.setattr(netsetup, 'run_powershell', broken)
    assert netsetup.adapters() is None and netsetup.classify(netsetup.adapters()) == 'unknown'


@windows_only
def test_status_reads_the_list(monkeypatch):
    monkeypatch.setattr(netsetup, 'run_powershell', lambda s, timeout=25: '[]')
    assert netsetup.status() == 'no_adapter'


def test_the_scope_is_the_same_as_setup_usb_ps1():
    tool = (ROOT / 'tools' / 'goggles-recv' / 'setup-usb.ps1').read_text(encoding='utf-8')
    assert "-match '%s'" % netsetup.USB_MATCH in tool
    script = netsetup.SETUP_SCRIPT
    assert "-match '%s'" % netsetup.USB_MATCH in script
    for needed in ("'192.168.60.1' -PrefixLength 24", '$_.InterfaceIndex -ne $index', "-notlike '169.254.*'",
                   '$devices.Count -gt 1'):
        assert needed in script, needed
    for never in ('Set-DnsClient', 'Disable-NetAdapter', 'Restart-NetAdapter', 'Set-NetAdapter', 'netsh',
                  'DefaultGateway', 'Rename-NetAdapter', 'Remove-NetIPAddress'):
        assert never not in script, never


@pytest.fixture
def elevated(monkeypatch):
    calls = []

    def make(code, text=None):
        def fake(exe, params, wait_s):
            calls.append((exe, params, wait_s))
            m = re.search(r'-Result (?:"([^"]+)"|(\S+))$', params)
            script = re.search(r'-File (?:"([^"]+)"|(\S+))', params)
            calls[-1] += (Path(script.group(1) or script.group(2)).read_text(encoding='utf-8-sig'),)
            if text is not None:
                Path(m.group(1) or m.group(2)).write_text(text, encoding='utf-8')
            return code
        monkeypatch.setattr(netsetup, 'run_elevated', fake)
    make.calls = calls
    return make


@windows_only
@pytest.mark.parametrize('code, text, result, detail', [
    (0, 'added 192.168.60.1/24 to the goggles adapter', 'ok', 'added 192.168.60.1/24 to the goggles adapter'),
    ('declined', None, 'cancelled', ''),
    ('no-answer', None, 'cancelled', ''),
    ('unfinished', None, 'failed', 'the network step did not finish in time'),
    ('failed', None, 'failed', 'Windows could not start the network step'),
    (1, 'Another network of this PC already uses 192.168.60.x addresses', 'failed',
     'Another network of this PC already uses 192.168.60.x addresses'),
])
def test_setup_is_one_elevated_run_with_its_result(elevated, code, text, result, detail):
    elevated(code, text)
    assert netsetup.setup(wait_s=7) == {'result': result, 'detail': detail}
    assert len(elevated.calls) == 1
    exe, params, wait_s, script = elevated.calls[0]
    assert wait_s == 7 and exe.lower().endswith(os.path.join('windowspowershell', 'v1.0', 'powershell.exe'))
    assert os.path.isabs(exe) and '-ExecutionPolicy Bypass' in params and script == netsetup.SETUP_SCRIPT
    folder = re.search(r'-File (?:"([^"]+)"|(\S+))', params)
    assert not Path(folder.group(1) or folder.group(2)).parent.exists()     # the temporary script is removed


@windows_only
def test_the_elevation_is_winpnps_one_prompt(monkeypatch):
    import winpnp
    seen = []
    monkeypatch.setattr(winpnp, 'run_elevated_exe', lambda exe, params, wait_s: seen.append((exe, params, wait_s)) or 0)
    assert netsetup.run_elevated('C:/x/powershell.exe', '-File a', 5) == 0
    assert seen == [('C:/x/powershell.exe', '-File a', 5)]
    seen.clear()
    assert winpnp.run_elevated(['--restore-usb'], wait_s=9) == 0          # the program's own elevation is unchanged
    exe, params, wait_s = seen[0]
    assert exe == sys.executable and params.endswith('--restore-usb') and wait_s == 9
