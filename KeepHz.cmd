@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0packaging\windows\bootstrap.ps1" %*
if errorlevel 1 (
  echo.
  echo KeepHz could not start. Read the message above and docs\START_HERE.md.
  pause
  exit /b 1
)
