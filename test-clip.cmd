@echo off
cd /d "%~dp0"
set "PATH=%LOCALAPPDATA%\Microsoft\WinGet\Links;%PATH%"
echo Sending a test clip to Telegram...
py -3.12 -m tracker.clipper https://www.youtube.com/watch?v=krzeYGbcGeo
echo.
pause
