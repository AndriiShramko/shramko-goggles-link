"""The goggles' network adapter on Windows: is it there, and does this PC have the address the liveview needs?

Part of Shramko Goggles Link (AGPL-3.0-or-later).

The adapter is found only by its USB identity (`USB\\VID_2CA3&PID_0020`, Win32_NetworkAdapter.PNPDeviceID), never by
name, like tools/goggles-recv/setup-usb.ps1. States:

    no_adapter   no DJI RNDIS adapter
    several      more than one, and none of them has an address on 192.168.60.x/24 (they all look the same)
    ready        an adapter has a 192.168.60.x/24 address (set earlier, or handed out by the goggles' DHCP)
    needs_setup  one adapter without such an address (only 169.254.x, or none)
    unknown      not Windows, or the list could not be read

`setup()` adds 192.168.60.1/24 to that one adapter through ONE elevated PowerShell run (one Windows prompt,
orchestrator/winpnp.run_elevated_exe). The script is the logic of setup-usb.ps1 without -Restore; it changes no other
adapter, gateway, DNS, firewall or driver. Every PowerShell call is behind `run_powershell` / `run_elevated`, which
the tests replace.
"""
import json
import os
import shutil
import subprocess
import tempfile

STATES = ('no_adapter', 'several', 'needs_setup', 'ready', 'unknown')

#: The scope, fixed in code: the one DJI RNDIS adapter by USB identity (Goggles 3, N3, Goggles 2, Integra).
USB_MATCH = r'^USB\\VID_2CA3&PID_0020(?:&|\\)'

_LIST_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$out = @()
foreach ($d in @(Get-CimInstance Win32_NetworkAdapter | Where-Object { $_.PNPDeviceID -match '%(match)s' })) {
    $ips = @()
    $guid = "$($d.GUID)".Trim('{}')
    $a = @(Get-NetAdapter -IncludeHidden -ErrorAction SilentlyContinue |
           Where-Object { $_.InterfaceGuid.ToString().Trim('{}') -eq $guid })
    if ($a.Count -eq 1) {
        $ips = @(Get-NetIPAddress -InterfaceIndex $a[0].ifIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue |
                 ForEach-Object { @{ ip = $_.IPAddress; prefix = [int]$_.PrefixLength } })
    }
    $out += @{ guid = $guid; code = [int]$d.ConfigManagerErrorCode; ips = $ips }
}
ConvertTo-Json -InputObject @($out) -Depth 4 -Compress
""" % {'match': USB_MATCH}

SETUP_SCRIPT = r"""# Shramko Goggles Link: give the DJI goggles' RNDIS adapter 192.168.60.1/24 (the logic of setup-usb.ps1).
# Only that adapter, found by USB identity; no gateway, DNS, firewall, driver or other adapter is changed.
param([string]$Result)
$ErrorActionPreference = 'Stop'
function Done([string]$text, [int]$code) {
    if ($Result) { Set-Content -LiteralPath $Result -Value $text -Encoding UTF8 }
    exit $code
}
try {
    $devices = @(Get-CimInstance Win32_NetworkAdapter | Where-Object { $_.PNPDeviceID -match '%(match)s' })
    if ($devices.Count -eq 0) { throw 'No DJI goggles network adapter was found (VID 2CA3, PID 0020). Plug the goggles in. On the goggles, "OTG Wired Connection to Computer" must be on (Settings > About; change it with the cable out) and "Share Liveview to Mobile Device via Wi-Fi" on (in OTG mode it shares over the cable).' }
    if ($devices.Count -gt 1) { throw "$($devices.Count) DJI network adapters were found and they all look the same. Unplug every DJI device except the goggles and try again. Nothing has been changed." }
    $device = $devices[0]
    if ($device.ConfigManagerErrorCode -ne 0) { throw "Windows could not activate the goggles USB device (code $($device.ConfigManagerErrorCode)). Reconnect the cable." }
    $adapter = @(Get-NetAdapter -IncludeHidden | Where-Object { $_.InterfaceGuid.ToString().Trim('{}') -eq "$($device.GUID)".Trim('{}') })
    if ($adapter.Count -ne 1) { throw 'The RNDIS driver has not created a usable adapter for the goggles yet. Reconnect the cable and try again.' }
    $index = $adapter[0].ifIndex
    $addresses = @(Get-NetIPAddress -InterfaceIndex $index -AddressFamily IPv4 -ErrorAction SilentlyContinue)
    $inside = @($addresses | Where-Object { $_.IPAddress -like '192.168.60.*' -and $_.PrefixLength -eq 24 })
    if ($inside.Count -gt 0) { Done "ready: the goggles adapter already has $($inside[0].IPAddress)/24" 0 }
    if (@($addresses | Where-Object { $_.IPAddress -notlike '169.254.*' }).Count -gt 0) { throw 'The goggles adapter already has a different address. It has not been changed; review it manually.' }
    $conflict = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
      Where-Object { $_.IPAddress -like '192.168.60.*' -and $_.InterfaceIndex -ne $index }
    if ($conflict) { throw 'Another network of this PC already uses 192.168.60.x addresses, so the goggles would be mixed up with it. No network settings have been changed.' }
    $backupDir = Join-Path $env:ProgramData 'ShramkoGogglesLink'
    $backupPath = Join-Path $backupDir ("$($device.GUID)".Trim('{}') + '.json')
    New-Item -ItemType Directory -Force $backupDir | Out-Null
    if (!(Test-Path $backupPath)) {
        [pscustomobject]@{ Guid = $device.GUID; Dhcp = (Get-NetIPInterface -InterfaceIndex $index -AddressFamily IPv4).Dhcp.ToString(); Added = $true } |
          ConvertTo-Json | Set-Content -Encoding UTF8 $backupPath
    }
    New-NetIPAddress -InterfaceIndex $index -IPAddress '192.168.60.1' -PrefixLength 24 -AddressFamily IPv4 | Out-Null
    Done 'added 192.168.60.1/24 to the goggles adapter' 0
}
catch {
    Done ("$_") 1
}
""" % {'match': USB_MATCH}


def powershell_exe():
    """Windows PowerShell by its absolute path (never a powershell.exe from the current folder or PATH)."""
    root = os.environ.get('SystemRoot') or r'C:\Windows'
    return os.path.join(root, 'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe')


def run_powershell(script, timeout=25):
    """Run a read-only PowerShell script, hidden; its stdout. OSError / SubprocessError on failure."""
    done = subprocess.run([powershell_exe(), '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
                           '-Command', script], capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL,
                          creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if done.returncode != 0:
        raise OSError('PowerShell exit code %s' % done.returncode)
    return done.stdout.decode('utf-8', 'replace')


def run_elevated(exe, params, wait_s):
    """One Windows elevation prompt for `exe params` (winpnp.run_elevated_exe): exit code or an ELEVATION_* word."""
    import shramko_goggles_link  # noqa: F401 - puts orchestrator/ on sys.path, as gui/stream.py does
    import winpnp
    return winpnp.run_elevated_exe(exe, params, wait_s)


def adapters():
    """[{'guid', 'code', 'ips': [{'ip', 'prefix'}]}] of the DJI RNDIS adapters, or None when unreadable."""
    try:
        text = run_powershell(_LIST_SCRIPT).strip()
        data = json.loads(text) if text else []
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    if isinstance(data, dict):
        data = [data]
    return [d for d in data if isinstance(d, dict)] if isinstance(data, list) else None


def _ips(adapter):
    ips = adapter.get('ips') or []
    if isinstance(ips, dict):
        ips = [ips]
    return [(str(i.get('ip', '')), i.get('prefix')) for i in ips if isinstance(i, dict)]


def classify(found):
    """The state (STATES) of a list from adapters()."""
    if found is None:
        return 'unknown'
    if not found:
        return 'no_adapter'
    for a in found:
        if any(ip.startswith('192.168.60.') and prefix == 24 for ip, prefix in _ips(a)):
            return 'ready'
    return 'several' if len(found) > 1 else 'needs_setup'


def status():
    """The goggles adapter's state now (STATES); 'unknown' off Windows."""
    if os.name != 'nt':
        return 'unknown'
    return classify(adapters())


def setup(wait_s=120):
    """Give the goggles adapter 192.168.60.1/24 with one elevation prompt.
    -> {'result': 'ok'|'cancelled'|'failed', 'detail': plain English text ('' when there is nothing to add)}."""
    if os.name != 'nt':
        return {'result': 'failed', 'detail': 'the network step is for Windows only'}
    from_winpnp = ('declined', 'no-answer', 'unfinished', 'failed')
    folder = tempfile.mkdtemp(prefix='ggl-net-')
    try:
        script = os.path.join(folder, 'goggles-network.ps1')
        result = os.path.join(folder, 'result.txt')
        with open(script, 'w', encoding='utf-8-sig') as f:
            f.write(SETUP_SCRIPT)
        params = subprocess.list2cmdline(['-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
                                          '-WindowStyle', 'Hidden', '-File', script, '-Result', result])
        try:
            code = run_elevated(powershell_exe(), params, wait_s)
        except Exception as error:  # noqa: BLE001 - reported, never a trace
            return {'result': 'failed', 'detail': 'the elevated step could not start: %s' % error}
        text = ''
        try:
            with open(result, encoding='utf-8-sig') as f:
                text = f.read().strip()
        except OSError:
            pass
        if code in ('declined', 'no-answer'):
            return {'result': 'cancelled', 'detail': ''}
        if code == 'unfinished':
            return {'result': 'failed', 'detail': 'the network step did not finish in time'}
        if code in from_winpnp:
            return {'result': 'failed', 'detail': 'Windows could not start the network step'}
        if code == 0:
            return {'result': 'ok', 'detail': text}
        return {'result': 'failed', 'detail': text or 'the network step ended with code %s' % code}
    finally:
        shutil.rmtree(folder, ignore_errors=True)
