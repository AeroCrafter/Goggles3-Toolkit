# Fetch upstream sources at pinned commits into _upstream/ (gitignored).
# ASCII only. Run from repo root:  powershell -ExecutionPolicy Bypass -File scripts\fetch_upstreams.ps1
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$dest = Join-Path $root '_upstream'
New-Item -ItemType Directory -Force -Path $dest | Out-Null

$repos = @(
    @{ name = 'goggles-bridge'; url = 'https://github.com/Ammaar-Alam/goggles-bridge.git'; commit = 'f15306426c0ba063daec9acf4dfdcf4538f5be69'; pr = $null },
    @{ name = 'toolya';         url = 'https://github.com/grom-labs/toolya.git';          commit = '62ad6ab50431ee711fc8c3356bfe6cfcd58458cf'; pr = $null },
    @{ name = 'natartos';       url = 'https://github.com/grom-labs/natartos.git';        commit = 'f51ba1de3c288e4bd931928750f281b464577c9e'; pr = '5' }
)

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
