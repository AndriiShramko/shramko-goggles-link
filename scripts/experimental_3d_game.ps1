# experimental_3d_game.ps1: an Unreal Engine game in stereo 3D in DJI Goggles 3 (EXPERIMENTAL, see
# docs/experimental-3d.md). Starts, in this order:
#   1. this program with --experimental-3d in its own window: the goggles go to DJI's 3D display mode and the desktop
#      to 2560x1440 (skipped when that session already runs)
#   2. SteamVR with the VRto3D driver: its side-by-side window takes the desktop's size when SteamVR starts, so
#      SteamVR must start after step 1
#   3. the game, from its folder (Steam would show a launch chooser hidden behind the 3D window)
#   4. UEVR into the game (Windows asks for administrator rights)
#   5. Ctrl+F8: the 3D window to the front and the keyboard to the game
# To end: close the game, close SteamVR, then Ctrl+C (or close) the "Shramko Goggles Link" window.
#
# Example (FPV LOGIC, the game this was tested with):
#   powershell -ExecutionPolicy Bypass -File scripts\experimental_3d_game.ps1 -Uevr C:\Tools\uevr `
#       -GameDir "C:\Program Files (x86)\Steam\steamapps\common\FPV LOGIC" -GameExe FPVLOGIC.exe `
#       -GameProcess FPVLOGIC-Win64-Shipping
# Part of Shramko Goggles Link (AGPL-3.0-or-later).
param(
    [Parameter(Mandatory = $true)][string]$Uevr,          # folder with UEVRInjector.exe (UEVR nightly)
    [Parameter(Mandatory = $true)][string]$GameDir,       # the game's install folder
    [Parameter(Mandatory = $true)][string]$GameExe,       # the file to start in it
    [Parameter(Mandatory = $true)][string]$GameProcess,   # the process UEVR attaches to (without .exe)
    [string]$Python = 'python',                           # Python that runs this program from source
    [int]$MenuSeconds = 35                                # time the game needs to reach its main menu
)
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
foreach ($f in (Join-Path $Uevr 'UEVRInjector.exe'), (Join-Path $GameDir $GameExe), (Join-Path $repo 'shramko_goggles_link.py')) {
    if (-not (Test-Path $f)) { throw "not found: $f" }
}
foreach ($n in 'vrserver', 'vrmonitor', $GameProcess) {
    if (Get-Process $n -ErrorAction SilentlyContinue) { throw "$n already runs: close the game and SteamVR first" }
}

# The desktop's width, read in a new process each time: a running PowerShell keeps the size it saw at its start.
$widthCmd = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes(@'
$ProgressPreference = 'SilentlyContinue'
Add-Type -Namespace W -Name F -MemberDefinition '[DllImport("user32.dll")] public static extern bool SetProcessDPIAware(); [DllImport("user32.dll")] public static extern int GetSystemMetrics(int i);'
[void][W.F]::SetProcessDPIAware(); [W.F]::GetSystemMetrics(0)
'@))
function Desktop-Width {
    $o = & powershell -NoProfile -NonInteractive -OutputFormat Text -EncodedCommand $widthCmd 2>$null | Select-Object -Last 1
    $w = 0
    if (-not [int]::TryParse(("$o").Trim(), [ref]$w)) { throw "desktop size unreadable: $o" }
    $w
}
function Wait-Until([scriptblock]$ok, [int]$s) { $i = 0; while (-not (& $ok) -and $i -lt $s) { Start-Sleep -Seconds 1; $i++ }; return (& $ok) }
Add-Type -Namespace W -Name K -MemberDefinition '[DllImport("user32.dll")] public static extern void keybd_event(byte vk, byte scan, uint flags, System.UIntPtr extra);'

if ((Desktop-Width) -eq 2560) {
    Write-Host '1/5 the 3D session already runs (desktop 2560x1440)'
} else {
    Write-Host '1/5 3D session to the goggles (own window; the first start can take 3 minutes)...'
    Start-Process cmd -ArgumentList '/k', "cd /d `"$repo`" && `"$Python`" -X utf8 shramko_goggles_link.py --cli --experimental-3d"
    if (-not (Wait-Until { (Desktop-Width) -eq 2560 } 420)) {
        throw 'the desktop did not go to 2560x1440 within 7 min: see the Shramko Goggles Link window (does the monitor offer 2560x1440?)'
    }
    Start-Sleep -Seconds 5
}

Write-Host '2/5 SteamVR + VRto3D...'
Start-Process 'steam://rungameid/250820'
if (-not (Wait-Until { Get-Process vrcompositor -ErrorAction SilentlyContinue } 60)) { throw 'SteamVR did not start' }
Start-Sleep -Seconds 8

Write-Host '3/5 the game...'
Start-Process -FilePath (Join-Path $GameDir $GameExe) -WorkingDirectory $GameDir
if (-not (Wait-Until { Get-Process $GameProcess -ErrorAction SilentlyContinue } 90)) { throw "the game ($GameProcess) did not start" }
Start-Sleep -Seconds $MenuSeconds

Write-Host '4/5 UEVR into the game (Windows asks for administrator rights: Yes)...'
Start-Process -FilePath (Join-Path $Uevr 'UEVRInjector.exe') -ArgumentList "--attach=$GameProcess" -WorkingDirectory $Uevr -Verb RunAs
$in = Wait-Until { (Get-Process $GameProcess -ErrorAction SilentlyContinue).Modules | Where-Object { $_.ModuleName -eq 'UEVRBackend.dll' } } 60
if (-not $in) { throw 'UEVR did not get into the game' }
Start-Sleep -Seconds 15

Write-Host '5/5 Ctrl+F8: the 3D window to the front, the keyboard to the game'
foreach ($k in 0x11, 0x77) { [W.K]::keybd_event([byte]$k, 0, 0, [UIntPtr]::Zero); Start-Sleep -Milliseconds 50 }
foreach ($k in 0x77, 0x11) { [W.K]::keybd_event([byte]$k, 0, 2, [UIntPtr]::Zero); Start-Sleep -Milliseconds 50 }
Write-Host 'Done. Do not click into the picture; if the keyboard stops: Ctrl+F8 twice. Insert = UEVR menu, Ctrl+Home = VRto3D menu, Ctrl+F3/F4 = depth.'
