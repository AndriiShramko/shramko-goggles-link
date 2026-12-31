# Fetch upstream sources at the pinned commits of scripts/upstreams.txt into _upstream/ (gitignored).
# Linux and macOS use fetch_upstreams.sh, which reads the same list.
# ASCII only. Run from repo root:  powershell -ExecutionPolicy Bypass -File scripts\fetch_upstreams.ps1
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$dest = Join-Path $root '_upstream'
New-Item -ItemType Directory -Force -Path $dest | Out-Null

$repos = @(foreach ($line in Get-Content (Join-Path $PSScriptRoot 'upstreams.txt')) {
    $line = $line.Trim()
    if (-not $line -or $line.StartsWith('#')) { continue }
    $f = $line -split '\s+'
    if ($f.Count -ne 4) { throw ("scripts/upstreams.txt: expected 4 fields in the line of {0}" -f $f[0]) }
    @{ name = $f[0]; url = $f[1]; commit = $f[2]; pr = $(if ($f[3] -eq '-') { $null } else { $f[3] }) }
})

foreach ($r in $repos) {
    $path = Join-Path $dest $r.name
    if (-not (Test-Path $path)) {
        git clone -c core.autocrlf=false $r.url $path
    }
    if ($r.pr) { git -C $path fetch origin ("pull/{0}/head" -f $r.pr) }
    git -C $path fetch origin $r.commit
    git -C $path checkout --detach $r.commit
    Write-Host ("{0} -> {1}" -f $r.name, (git -C $path rev-parse --short HEAD))
}
Write-Host 'Upstreams ready in _upstream/'
