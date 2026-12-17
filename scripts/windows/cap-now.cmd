@echo off
cd /d C:\KeepHz
del /q shot*.png cap.done 2>nul
set "PATH=%PATH%;%LOCALAPPDATA%\Microsoft\WinGet\Links"
for /l %%i in (1,1,5) do (
  ffmpeg -hide_banner -loglevel error -f gdigrab -framerate 5 -i desktop -frames:v 1 -y shot%%i.png
  ping -n 13 127.0.0.1 >nul
)
echo done > cap.done
