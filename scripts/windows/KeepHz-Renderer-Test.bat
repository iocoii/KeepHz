@echo off
rem KeepHz - A/B dei renderer: finestra visibile ma nera vs immagine reale.
rem Ogni opzione apre il player per 22 secondi sul flusso da 12347, poi lo chiude e
rem ritorna al menu. Guarda la finestra: se vedi il gioco hai trovato il renderer buono.
setlocal enabledelayedexpansion
set "URL=tcp://192.0.2.10:12347"
where ffplay >nul 2>nul || set "PATH=%PATH%;%LOCALAPPDATA%\Microsoft\WinGet\Links"
where mpv    >nul 2>nul || set "PATH=%PATH%;%LOCALAPPDATA%\Microsoft\WinGet\Links;%LOCALAPPDATA%\Microsoft\WinGet\Packages\mpv.mpv_Microsoft.Winget.Source_8wekyb3d8bbwe\mpv-release-x86_64"

echo ============================================================
echo  KeepHz - test renderer   (flusso: %URL%)
echo  Se la finestra e' NERA: nota il numero del test e dimmelo.
echo ============================================================
:menu
echo.
echo  1) ffplay  decode SOFTWARE            (-hwaccel none)
echo  2) ffplay  hardware D3D11VA           (-hwaccel d3d11va)
echo  3) ffplay  hardware DXVA2             (-hwaccel dxva2)
echo  4) ffplay  come lo hai lanciato tu    (-hwaccel auto)
echo  5) ffplay  software + formato forzato (-hwaccel none -vf format=yuv420p)
echo  6) mpv     decode SOFTWARE            (--hwdec=no)
echo  7) mpv     hardware auto              (--hwdec=auto-safe)
echo  8) mpv     software senza GPU         (--vo=gpu --hwdec=no) come riferimento
echo  0) esci
choice /c 123456780 /n /m "scelta: "
if errorlevel 9 goto :eof
if errorlevel 8 goto :t_mpv_gpu_sw
if errorlevel 7 goto :t_mpv_auto
if errorlevel 6 goto :t_mpv_sw
if errorlevel 5 goto :t_sw_fmt
if errorlevel 4 goto :t_auto
if errorlevel 3 goto :t_dxva2
if errorlevel 2 goto :t_d3d11
goto :t_sw

:t_sw
call :run ffplay -v warning -hwaccel none -f mpegts -window_title KeepHz "%URL%?listen=0"
goto :menu
:t_d3d11
call :run ffplay -v warning -hwaccel d3d11va -f mpegts -window_title KeepHz "%URL%?listen=0"
goto :menu
:t_dxva2
call :run ffplay -v warning -hwaccel dxva2 -f mpegts -window_title KeepHz "%URL%?listen=0"
goto :menu
:t_auto
call :run ffplay -v warning -hwaccel auto -f mpegts -window_title KeepHz "%URL%?listen=0"
goto :menu
:t_sw_fmt
call :run ffplay -v warning -hwaccel none -vf format=yuv420p -f mpegts -window_title KeepHz "%URL%?listen=0"
goto :menu
:t_mpv_sw
call :run mpv --no-border --title=KeepHz --geometry=1280x800+60+60 --hwdec=no --demuxer-lavf-format=mpegts --profile=fast "%URL%"
goto :menu
:t_mpv_auto
call :run mpv --no-border --title=KeepHz --geometry=1280x800+60+60 --hwdec=auto-safe --demuxer-lavf-format=mpegts --profile=fast "%URL%"
goto :menu
:t_mpv_gpu_sw
call :run mpv --no-border --title=KeepHz --geometry=1280x800+60+60 --vo=gpu --hwdec=no --gpu-api=direct3d11 --demuxer-lavf-format=mpegts "%URL%"
goto :menu

:run
echo.
echo [*] %1 %2 %3 %4 %5 %6 %7 %8
echo [*] finestra 'KeepHz' per 22 secondi, poi si chiude da sola
start "" %*
timeout /t 22 >nul
taskkill /im %1.exe /f >nul 2>&1
exit /b 0
