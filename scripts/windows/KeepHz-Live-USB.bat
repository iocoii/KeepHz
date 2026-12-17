@echo off
rem ============================================================
rem  KeepHz - LIVE SU USB, un solo doppio click.
rem  1. sveglia il tablet, toglie il lock, mette COD in foreground
rem     (a schermo spento il motore codifica 0,1 FPS e il player
rem     non ha abbastanza dati da sondare: finestra nera)
rem  2. apre adb forward 12347
rem  3. apre la finestra "KeepHz" e la riavvia da sola
rem  NON chiudere questa console.
rem ============================================================
setlocal enabledelayedexpansion
set "PATH=%PATH%;%LOCALAPPDATA%\Microsoft\WinGet\Links"
set "PT=%LOCALAPPDATA%\Microsoft\WinGet\Packages\Google.PlatformTools_Microsoft.Winget.Source_8wekyb3d8bbwe\platform-tools"
if exist "%PT%\adb.exe" set "PATH=%PATH%;%PT%"
title KeepHz USB - non chiudere questa finestra
where adb    >nul 2>nul || (echo [-] adb non trovato   - winget install -e --id Google.PlatformTools & pause & exit /b 1)
where ffplay >nul 2>nul || (echo [-] ffplay non trovato - winget install -e --id Gyan.FFmpeg & pause & exit /b 1)

echo === [1/3] tablet in foreground ===
adb get-state >nul 2>nul || (echo [-] adb non vede il tablet: cavo, poi "Consenti debug USB" sul tablet. & pause & exit /b 1)
adb shell "input keyevent KEYCODE_WAKEUP"
adb shell "wm dismiss-keyguard"
timeout /t 1 >nul
adb shell "wm dismiss-keyguard"
adb shell "am start -n com.activision.callofduty.shooter/com.tencent.tmgp.cod.CODMainActivity"

echo.
echo === [2/3] forward USB ===
adb forward tcp:12345 tcp:12345 >nul
adb forward tcp:12347 tcp:12347 >nul
timeout /t 6 >nul
set "TICK="
for /f "tokens=1,* delims=[" %%a in ('adb shell "tail -c 400 /data/local/tmp/keephz.log" ^| findstr "A/V Active"') do set "TICK=%%b"
echo [i] !TICK!
echo [i] se qui i FPS sono vicini a 0, il tablet non sta mostrando niente:
echo     sveglia/sblocco e COD in foreground sono tutto quello che serve.
echo.
echo === [3/3] finestra KeepHz ===
echo [*] in TikTok LIVE Studio: Sorgenti -^> Cattura finestra -^> "KeepHz"
echo [*] Audio: lascia attivo Audio desktop (e' l'AAC del tablet), microfono AudioRelay
echo.
:loop
echo [%time%] ffplay -hwaccel auto tcp://127.0.0.1:12347
ffplay -v warning -hwaccel auto -fflags nobuffer+genpts -flags low_delay -probesize 262144 -analyzeduration 500000 -framedrop -window_title KeepHz -f mpegts "tcp://127.0.0.1:12347?listen=0"
echo.
echo [%time%] ffplay terminato (code %errorlevel%): riprovo tra 2 secondi.
timeout /t 2 >nul
goto loop
