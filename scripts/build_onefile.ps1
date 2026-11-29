# Build the single-file installer installer-out\onefile-dist\ShramkoGogglesLink-Setup.exe.
# ASCII only. Run from anywhere:
#   powershell -ExecutionPolicy Bypass -File scripts\build_onefile.ps1
# Needs Python 3.11 with PyInstaller 6.x and pyusb (set SHRAMKO_PY to pick the interpreter),
# goggles-mods\dist built by goggles-mods\build.sh, and the programs named in packaging\*.spec.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$py = $env:SHRAMKO_PY
if (-not $py) { $py = 'python' }
& $py -m PyInstaller --noconfirm --clean `
    --distpath (Join-Path $root 'installer-out\onefile-dist') `
    --workpath (Join-Path $root 'installer-out\onefile-build') `
    (Join-Path $root 'packaging\ShramkoGogglesLink-Setup.spec')
if ($LASTEXITCODE -ne 0) { throw ('PyInstaller failed with code {0}' -f $LASTEXITCODE) }
$exe = Join-Path $root 'installer-out\onefile-dist\ShramkoGogglesLink-Setup.exe'
$hash = (Get-FileHash -Algorithm SHA256 $exe).Hash.ToLower()
Write-Host ('built {0} ({1} bytes)' -f $exe, (Get-Item $exe).Length)
Write-Host ('SHA256 {0}' -f $hash)
