@echo off
cd /d "%~dp0"
set "PATH=%LOCALAPPDATA%\Microsoft\WinGet\Links;%PATH%"
echo Testing a long interview: Gemini picks the key minute, then it is cut and sent...
py -3.12 -m tracker.clipper https://www.youtube.com/watch?v=GZ5yON9Bhpk
echo.
pause
