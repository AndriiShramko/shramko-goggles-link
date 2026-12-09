# Give the DJI Goggles 3 RNDIS adapter the address the liveview stream expects.
#
# Part of Shramko Goggles Link (AGPL-3.0-or-later).
#
# Run this once, as Administrator, with the goggles plugged in and set to *OTG Wired
# Connection* + *LiveView sharing*. It adds 192.168.60.1/24 to the goggles' adapter
# and nothing else: it never touches Wi-Fi, Ethernet, or any adapter selected by name,
# and it changes no gateway, DNS, firewall, driver or adapter reset. The previous
# configuration of that one adapter is saved so `-Restore` can put it back.
#
#   powershell -ExecutionPolicy Bypass -File setup-usb.ps1            # set it up
#   powershell -ExecutionPolicy Bypass -File setup-usb.ps1 -Restore   # undo it
#
# Adapted from goggle-3-liveview's Prepare-Usb.ps1 (knpuma, MIT).

param([switch]$Restore)
$ErrorActionPreference = 'Stop'
try {
    # The scope is fixed in code: the one DJI Goggles 3 RNDIS adapter, by USB identity.
    $devices = @(Get-CimInstance Win32_NetworkAdapter | Where-Object {
        $_.PNPDeviceID -match '^USB\\VID_2CA3&PID_0020(?:&|\\)'
    })
    if ($devices.Count -ne 1) {
        throw 'Exactly one DJI Goggles 3 RNDIS adapter is required (VID 2CA3, PID 0020). Plug the goggles in and turn on OTG Wired Connection + LiveView sharing.'
    }
    $device = $devices[0]
    if (!$Restore -and $device.ConfigManagerErrorCode -ne 0) {
        throw "Windows could not activate the goggles USB device (code $($device.ConfigManagerErrorCode)). Reconnect the cable, or in a virtual machine check USB forwarding."
    }
    $adapter = Get-NetAdapter -IncludeHidden | Where-Object { $_.InterfaceGuid.ToString().Trim('{}') -eq $device.GUID.Trim('{}') }
    if (@($adapter).Count -ne 1) {
        throw 'The RNDIS driver has not created a usable adapter for the goggles yet. Reconnect the cable and run this again.'
    }
    $index = $adapter.ifIndex
    $backupDir = Join-Path $env:ProgramData 'ShramkoGogglesLink'
    $backupPath = Join-Path $backupDir ($device.GUID.Trim('{}') + '.json')

    if ($Restore) {
        if (!(Test-Path $backupPath)) { throw 'No backup exists for this goggles adapter, so there is nothing to restore.' }
        $previous = Get-Content $backupPath -Raw | ConvertFrom-Json
        if ($previous.Added) {
            Get-NetIPAddress -InterfaceIndex $index -AddressFamily IPv4 -ErrorAction SilentlyContinue |
              Where-Object { $_.IPAddress -eq '192.168.60.1' } | Remove-NetIPAddress -Confirm:$false
        }
        if ($previous.Dhcp -eq 'Enabled') { Set-NetIPInterface -InterfaceIndex $index -AddressFamily IPv4 -Dhcp Enabled }
        Write-Host 'Restored the previous configuration of the goggles adapter.'
        exit 0
    }

    $addresses = @(Get-NetIPAddress -InterfaceIndex $index -AddressFamily IPv4 -ErrorAction SilentlyContinue)
    if (@($addresses | Where-Object { $_.IPAddress -eq '192.168.60.1' -and $_.PrefixLength -eq 24 }).Count -gt 0) {
        Write-Host 'The goggles adapter already has 192.168.60.1/24. Nothing to do.'
        exit 0
    }
    if (@($addresses | Where-Object { $_.IPAddress -ne '192.168.60.1' -and $_.IPAddress -notlike '169.254.*' }).Count -gt 0) {
        throw 'The goggles adapter already has a different static address. It has not been changed; review it manually.'
    }
    $conflict = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
      Where-Object { $_.IPAddress -eq '192.168.60.1' -and $_.InterfaceIndex -ne $index }
    if ($conflict) {
        throw '192.168.60.1 already belongs to another adapter. No network settings have been changed.'
    }

    New-Item -ItemType Directory -Force $backupDir | Out-Null
    if (!(Test-Path $backupPath)) {
        [pscustomobject]@{
            Guid = $device.GUID
            Dhcp = (Get-NetIPInterface -InterfaceIndex $index -AddressFamily IPv4).Dhcp.ToString()
            Added = $true
        } | ConvertTo-Json | Set-Content -Encoding UTF8 $backupPath
    }
    New-NetIPAddress -InterfaceIndex $index -IPAddress '192.168.60.1' -PrefixLength 24 -AddressFamily IPv4 | Out-Null
    Write-Host 'Added 192.168.60.1/24 to the goggles adapter. You can now run: python recv.py'
    exit 0
}
catch {
    Write-Error $_ -ErrorAction Continue
    exit 1
}