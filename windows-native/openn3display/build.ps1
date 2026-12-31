# Build n3_dxgi_nvenc.exe from the sources next to this file. ASCII only. Downloads nothing.
#   powershell -ExecutionPolicy Bypass -File windows-native\openn3display\build.ps1 -Toolchain <llvm-mingw folder> [-Out path\n3_dxgi_nvenc.exe]
# Toolchain: llvm-mingw-20261117-ucrt-x86_64 (https://github.com/mstorsjo/llvm-mingw/releases/tag/20261117); another
# release gives other bytes. The compiler line is the one of upstream's host/dxgi-nvenc-sender/build.ps1.
param(
    [Parameter(Mandatory = $true)][string]$Toolchain,
    [string]$Out = (Join-Path $PSScriptRoot 'n3_dxgi_nvenc.exe')
)
$ErrorActionPreference = 'Stop'
$sources = @{
    'host\dxgi-nvenc-sender\n3_dxgi_nvenc.cpp' = 'acba860140adfef33f0cafa78787d40cb2c3ceef6bf2d237f29e1524daaebd0a'
    'host\dxgi-nvenc-sender\nvEncodeAPI.h'     = '8776fddcb8febc6aec4d73989b1f21831eb30306bc583da55b4bf0c14a1dc228'
    'host\dxgi-nvenc-sender\nvenc_api_ver.h'   = '41e554c03179624c0b883bb81f998d8e7c8c36f5020140f2a569d3841e621384'
    'device\video0-rx\v0_link.h'               = 'aa92c347628f040d1aed3b07605076959aa5757353f60f001c7bf40109f39a65'
}
foreach ($f in $sources.Keys) {
    $got = (Get-FileHash (Join-Path $PSScriptRoot $f) -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($got -ne $sources[$f]) { throw "$f is $got, not the reviewed source" }
}
$cc = Join-Path $Toolchain 'bin\x86_64-w64-mingw32-clang++.exe'
if (-not (Test-Path $cc)) { throw "no compiler at $cc" }
$outFull = [System.IO.Path]::GetFullPath($Out)
Push-Location (Join-Path $PSScriptRoot 'host\dxgi-nvenc-sender')     # relative names, so the bytes do not depend on the folder
try {
    & $cc --version | Select-Object -First 1
    & $cc -O2 -std=c++17 -D_WIN32_WINNT=0x0A00 -Wall -Wextra -static '-Wl,--no-insert-timestamp' n3_dxgi_nvenc.cpp -o $outFull -ld3d11 -ldxgi -lws2_32 -luser32
    if ($LASTEXITCODE -ne 0) { throw "build failed ($LASTEXITCODE)" }
} finally { Pop-Location }
Write-Host ("{0}  n3_dxgi_nvenc.exe" -f (Get-FileHash $outFull -Algorithm SHA256).Hash.ToLowerInvariant())
