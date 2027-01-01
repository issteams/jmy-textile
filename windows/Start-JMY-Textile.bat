@echo off
setlocal
cd /d "%~dp0.."
if not exist "dist\index.html" (
  echo JMY Textile frontend files are missing. This installation may be incomplete.
  pause
  exit /b 1
)
where py.exe >nul 2>&1
if errorlevel 1 (
  where python.exe >nul 2>&1
  if errorlevel 1 (
    echo Python 3.10 or newer is required. Install Python from https://www.python.org/downloads/windows/
    pause
    exit /b 1
  )
)
start "JMY Textile Local Service" /min powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0windows\Run-JMY-Textile-Service.ps1"
for /l %%i in (1,1,30) do (
  powershell -NoProfile -Command "try { Invoke-RestMethod -Uri 'http://127.0.0.1:8787/api/health' -TimeoutSec 1 | Out-Null; exit 0 } catch { exit 1 }" >nul 2>&1
  if not errorlevel 1 goto ready
  timeout /t 1 /nobreak >nul
)
echo JMY Textile service did not start. Check Python installation or port 8787.
pause
exit /b 1
:ready
start "" "http://127.0.0.1:8787"
endlocal
