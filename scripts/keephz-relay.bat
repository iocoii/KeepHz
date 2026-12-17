@echo off
rem =====================================================================
rem  KeepHz wireless receiver - Windows 11 launcher
rem
rem  Same program as on Linux (tools\keephz_relay.py), standard library
rem  only: no pip installs, no vendor tooling, nothing Pop!_OS specific.
rem
rem  Push mode (tablet dials this PC, the direction you asked for):
rem      scripts\keephz-relay.bat
rem  Pull mode (this PC dials the tablet, needs no firewall rule at all):
rem      scripts\keephz-relay.bat --connect 192.0.2.10:12347
rem  Keep a recording next to the live feed:
rem      scripts\keephz-relay.bat --record capture.ts
rem
rem  OBS/TikTok Live Studio then keep pointing at 127.0.0.1:12347, exactly
rem  like over USB: no source has to be reconfigured when the cable goes.
rem =====================================================================
setlocal
set "RELAY=%~dp0..\tools\keephz_relay.py"

set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY (
    echo [-] Python 3 not found. Install it with:
    echo       winget install Python.Python.3
    echo     ^(the launcher looks for the "py" or "python" command^)
    exit /b 1
)

if not exist "%RELAY%" (
    echo [-] Missing receiver: %RELAY%
    exit /b 1
)

echo [*] Receiver on %COMPUTERNAME%: tablet dials TCP 12348, OBS uses 127.0.0.1:12347
echo [*] If the tablet never connects, allow it once ^(admin cmd^):
echo       netsh advfirewall firewall add rule name="KeepHz wireless" dir=in action=allow protocol=TCP localport=12348
echo.
%PY% "%RELAY%" --listen-port 12348 --local-port 12347 %*
endlocal
