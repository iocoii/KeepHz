@echo off
rem KeepHz - A/B del renderer con auto-screenshot del desktop.
rem Gira come attivita schedulata nella sessione interattiva (Sessione 2), cosi' le
rem finestre sono REALLY visibili e gdigrab le puo' fotografare.
set "PATH=%PATH%;%LOCALAPPDATA%\Microsoft\WinGet\Links"
cd /d C:\KeepHz
del /q cap_*.png cap.done 2>nul
set URL=tcp://192.0.2.10:12347?listen=0
set OPTS=-v warning -probesize 131672 -analyzeduration 200000 -fflags nobuffer+genpts -flags low_delay -framedrop -f mpegts -window_title KeepHz

echo [0] controllo: desktop senza player
ffmpeg -hide_banner -loglevel error -f gdigrab -framerate 10 -i desktop -frames:v 1 -y cap_control.png

echo [1] ffplay -hwaccel none
taskkill /im ffplay.exe /f >nul 2>&1
start "" ffplay %OPTS% -hwaccel none "%URL%"
ping -n 11 127.0.0.1 >nul
ffmpeg -hide_banner -loglevel error -f gdigrab -framerate 10 -i desktop -frames:v 1 -y cap_sw.png
taskkill /im ffplay.exe /f >nul 2>&1

echo [2] ffplay -hwaccel auto (quello che ha dato nero)
taskkill /im ffplay.exe /f >nul 2>&1
start "" ffplay %OPTS% -hwaccel auto "%URL%"
ping -n 6 127.0.0.1 >nul
ffmpeg -hide_banner -loglevel error -f gdigrab -framerate 10 -i desktop -frames:v 1 -y cap_auto_5s.png
ping -n 7 127.0.0.1 >nul
ffmpeg -hide_banner -loglevel error -f gdigrab -framerate 10 -i desktop -frames:v 1 -y cap_auto_11s.png
taskkill /im ffplay.exe /f >nul 2>&1

echo [3] ffplay -hwaccel d3d11va
taskkill /im ffplay.exe /f >nul 2>&1
start "" ffplay %OPTS% -hwaccel d3d11va "%URL%"
ping -n 11 127.0.0.1 >nul
ffmpeg -hide_banner -loglevel error -f gdigrab -framerate 10 -i desktop -frames:v 1 -y cap_d3d11.png
taskkill /im ffplay.exe /f >nul 2>&1

echo [4] due secondi di desktop di nuovo vuoto, per il confronto
ffmpeg -hide_banner -loglevel error -f gdigrab -framerate 10 -i desktop -frames:v 1 -y cap_end.png
echo done > cap.done
