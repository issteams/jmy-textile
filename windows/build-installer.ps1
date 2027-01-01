$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) { throw 'Node.js/npm is required only to build the installer. Install Node.js 20.19+ or 22.12+.' }
npm run build
$Candidates = @(
    'C:\Program Files (x86)\Inno Setup 6\ISCC.exe',
    'C:\Program Files\Inno Setup 6\ISCC.exe'
)
$Compiler = $Candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $Compiler) { throw 'Inno Setup 6 is required to create the .exe installer. Install it from https://jrsoftware.org/isinfo.php.' }
& $Compiler (Join-Path $Root 'installer\windows\JMY-Textile.iss')
Write-Host "Installer created in $(Join-Path $Root 'release')"
