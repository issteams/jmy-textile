$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$env:JMY_DATA_DIR = Join-Path $env:LOCALAPPDATA 'JMYTextile'
$env:JMY_PORT = '8787'
$Server = Join-Path $Root 'server.py'
if (Get-Command py.exe -ErrorAction SilentlyContinue) {
    & py.exe -3 $Server
} elseif (Get-Command python.exe -ErrorAction SilentlyContinue) {
    & python.exe $Server
} else {
    throw 'Python 3.10 or newer is required.'
}
