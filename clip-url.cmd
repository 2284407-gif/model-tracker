@echo off
cd /d "%~dp0"
set "PATH=%LOCALAPPDATA%\Microsoft\WinGet\Links;%PATH%"
set /p URL=Paste a YouTube link and press Enter: 
py -3.12 -m tracker.clipper "%URL%"
echo.
pause
