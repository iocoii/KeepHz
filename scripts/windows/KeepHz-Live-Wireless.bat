@echo off
rem ============================================================
rem  KeepHz - finestra wireless da dare in pasto a TikTok LIVE Studio
rem  cmd PURO, ffplay in primo piano: niente PowerShell fra te e il
rem  player, e i warning di FFmpeg si leggono in questa console.
rem  Se la finestra resta nera, c'e' scritto qui sotto perche'.
rem ============================================================
setlocal
set "PATH=%PATH%;%LOCALAPPDATA%\Microsoft\WinGet\Links"
where ffplay >nul 2>nul
if errorlevel 1 (
  echo [-] ffplay non trovato.   winget install -e --id Gyan.FFmpeg
  pause
  exit /b 1
)

set "IP=192.0.2.10"
set "PORT=12347"
set "URL=tcp://%IP%:%PORT%?listen=0"
set "PROBE_FAST=-probesize 262144 -analyzeduration 500000"
set "PROBE_BIG=-probesize 5000000 -analyzeduration 1000000"
set "COMMON=-v warning -fflags nobuffer+genpts -flags low_delay -framedrop -window_title KeepHz -f mpegts"

echo ============================================================
echo   tablet %IP%:%PORT%   -^>   finestra "KeepHz"
echo   Il probe deve restare sopra 193279 byte: sotto quella soglia
echo   ffmpeg non rileva lo stream HEVC e il player apre una finestra
echo   nera con l'audio che gira. 262144 = soglia + margine, misurato
echo   su tre join tardivi: un solo avviso transiente e poi silenzio.
echo ============================================================
echo.
echo   1) software decode              (-hwaccel none)    ^<-- consigliato
echo   2) hwaccel auto                 (-hwaccel auto)
echo   3) hardware D3D11VA esplicito   (-hwaccel d3d11va)
echo.
choice /c 123 /n /m "quale decoder: "
if errorlevel 3 goto d3d11
if errorlevel 2 goto auto
goto software

:software
set "HW=-hwaccel none"
goto askprobe
:auto
set "HW=-hwaccel auto"
goto askprobe
:d3d11
set "HW=-hwaccel d3d11va"
goto askprobe

:askprobe
echo.
echo   probe veloce 262 KB  (parte in ~0,2 s)      = premi N
echo   probe grande 5 MB    (il tuo test manuale)  = premi G
echo.
choice /c NG /n /m "quale probe: "
if errorlevel 2 (set "PROBE=%PROBE_BIG%") else (set "PROBE=%PROBE_FAST%")
goto loop

:loop
echo.
for /f "delims=" %%i in ('where ffplay') do echo [i] binario usato: %%i
echo [%time%] ffplay %COMMON% %PROBE% %HW% "%URL%"
ffplay %COMMON% %PROBE% %HW% "%URL%"
echo.
echo [%time%] ffplay terminato (code %errorlevel%): riconnessione tra 2 s.
echo        Chiudi questa console per fermare tutto.
timeout /t 2 >nul
goto loop
