$Root = Split-Path -Parent $PSScriptRoot
$Server = Join-Path $Root 'server.py'
$Processes = Get-CimInstance Win32_Process | Where-Object {
    $_.Name -match '^python(w)?\.exe$' -and $_.CommandLine -like "*$Server*"
}
if ($Processes) {
    $Processes | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
    Write-Host 'JMY Textile service stopped.'
} else {
    Write-Host 'No JMY Textile service was running from this installation.'
}
