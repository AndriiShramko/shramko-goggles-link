# Build sgl-capture-win.exe, the native Windows capture helper (Desktop Duplication + NVENC, or a
# Media Foundation hardware H.264 encoder). ASCII only.
# Needs Visual Studio 2022 or newer with "Desktop development with C++", and nvEncodeAPI.h from
# nv-codec-headers: run scripts\fetch_upstreams.ps1 first, or pass -Headers <folder with nvEncodeAPI.h>.
#   powershell -ExecutionPolicy Bypass -File windows-native\build.ps1 [-Out path\sgl-capture-win.exe]
# The helper is optional: without it the sender uses its ffmpeg pipelines.
param(
    [string]$Out = (Join-Path $PSScriptRoot 'sgl-capture-win.exe'),
    [string]$Headers = (Join-Path (Split-Path -Parent $PSScriptRoot) '_upstream\nv-codec-headers\include\ffnvcodec')
)
$ErrorActionPreference = 'Stop'
if (-not (Test-Path (Join-Path $Headers 'nvEncodeAPI.h'))) {
    throw "nvEncodeAPI.h not found in $Headers : run scripts\fetch_upstreams.ps1 or pass -Headers"
}
$vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
if (-not (Test-Path $vswhere)) { throw 'Visual Studio not found (no vswhere.exe)' }
$vs = & $vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if (-not $vs) { throw 'Visual Studio with the C++ x64 tools not found' }
$vcvars = Join-Path $vs 'VC\Auxiliary\Build\vcvars64.bat'
$src = Join-Path $PSScriptRoot 'sgl-capture-win.cpp'
$obj = Join-Path $env:TEMP 'sgl-capture-win-build'
New-Item -ItemType Directory -Force -Path $obj | Out-Null
# /MT: no Visual C++ runtime to install on the user's PC. /W4 /WX: warnings are errors.
$cl = "cl /nologo /std:c++17 /O2 /EHsc /W4 /WX /MT /permissive- /DUNICODE /D_UNICODE " +
      "/I`"$Headers`" `"$src`" /Fo`"$obj\sgl-capture-win.obj`" /Fe`"$Out`" /link /SUBSYSTEM:CONSOLE"
cmd /c "call `"$vcvars`" >nul 2>&1 && $cl"
if ($LASTEXITCODE -ne 0) { throw "build failed ($LASTEXITCODE)" }
Write-Host "built $Out"
