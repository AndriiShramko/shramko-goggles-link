# Build the single-file installer installer-out\onefile-dist\ShramkoGogglesLink-Setup-<version>.exe.
# ASCII only. Run from anywhere:
#   powershell -ExecutionPolicy Bypass -File scripts\build_onefile.ps1
# The version comes from __version__ in shramko_goggles_link.py and ends up in the file name,
# in the file properties and in the first line the program prints.
# Needs Python 3.13, no other version, with PyInstaller 6.x, pyusb, Pillow and pywebview: SHRAMKO_PY names its python.exe,
# otherwise the launcher is asked for it (py -3.13). The `python` of the PATH is never taken: PyInstaller bundles the
# Python it runs under, and the sending queue of Goggles 3 needs the fine clock of 3.13 (packaging\python_pin.py). Also
# goggles-mods\dist built by goggles-mods\build.sh, and the programs named in packaging\*.spec.
# SHRAMKO_FFMPEG must name the ffmpeg.exe whose SHA-256 is in packaging\licenses\ffmpeg-SOURCE.txt,
# not the FFmpeg the gates use; packaging\ffmpeg_pin.py stops the build otherwise.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$py = $env:SHRAMKO_PY
if (-not $py) {
    if (Get-Command py -ErrorAction SilentlyContinue) { $py = & py -3.13 -c 'import sys; print(sys.executable)' }
    if (-not $py) { throw 'Python 3.13 was not found (py -3.13): install it, or set SHRAMKO_PY to its python.exe; nothing was built' }
}
& $py (Join-Path $root 'packaging\python_pin.py')
if ($LASTEXITCODE -ne 0) { throw ('python pin: {0} is not Python 3.13 (see the lines above); nothing was built' -f $py) }
$m = Select-String -Path (Join-Path $root 'shramko_goggles_link.py') -Pattern "^__version__ = '(\d+\.\d+\.\d+)'"
if (-not $m) { throw 'no __version__ in shramko_goggles_link.py' }
$ver = $m.Matches[0].Groups[1].Value
$ico = Join-Path $root 'packaging\icon\shramko-goggles-link.ico'
if (-not (Test-Path $ico)) {
    & $py (Join-Path $root 'packaging\icon\make_icon.py')
    if ($LASTEXITCODE -ne 0) { throw 'the icon could not be drawn' }
}
# Only the FFmpeg pinned in packaging\licenses\ffmpeg-SOURCE.txt goes into the installer (the spec checks again).
& $py (Join-Path $root 'packaging\ffmpeg_pin.py')
if ($LASTEXITCODE -ne 0) { throw 'ffmpeg pin: the FFmpeg to bundle is not the pinned build (see the lines above); nothing was built' }
& $py -m PyInstaller --noconfirm --clean `
    --distpath (Join-Path $root 'installer-out\onefile-dist') `
    --workpath (Join-Path $root 'installer-out\onefile-build') `
    (Join-Path $root 'packaging\ShramkoGogglesLink-Setup.spec')
if ($LASTEXITCODE -ne 0) { throw ('PyInstaller failed with code {0}' -f $LASTEXITCODE) }
$exe = Join-Path $root ('installer-out\onefile-dist\ShramkoGogglesLink-Setup-{0}.exe' -f $ver)
if (-not (Test-Path $exe)) { throw ('expected {0}' -f $exe) }
& $py (Join-Path $root 'packaging\python_pin.py') $exe
if ($LASTEXITCODE -ne 0) { throw ('python pin: {0} does not hold Python 3.13 (see the lines above): do not publish it' -f $exe) }
$hash = (Get-FileHash -Algorithm SHA256 $exe).Hash.ToLower()
Write-Host ('built {0} ({1} bytes)' -f $exe, (Get-Item $exe).Length)
Write-Host ('version {0}' -f $ver)
Write-Host ('SHA256 {0}' -f $hash)
