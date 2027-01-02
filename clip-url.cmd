@echo off
cd /d "%~dp0"
set "PATH=%LOCALAPPDATA%\Microsoft\WinGet\Links;%PATH%"
set /p URL=Paste a YouTube link, or a link and a time like 11:21-12:10, then press Enter: 
py -3.12 -m tracker.clipper "%URL%"
echo.
pause
