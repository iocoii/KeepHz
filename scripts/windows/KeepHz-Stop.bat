@echo off
rem KeepHz - stops the engine on the tablet and puts the display settings back.
setlocal
set "REPO=C:\KeepHz\repo"
where adb >nul 2>nul || set "PATH=%PATH%;%LOCALAPPDATA%\Microsoft\WinGet\Packages\Google.PlatformTools_Microsoft.Winget.Source_8wekyb3d8bbwe\platform-tools"
powershell -NoProfile -ExecutionPolicy Bypass -File "%REPO%\scripts\keephz.ps1" -Stop
