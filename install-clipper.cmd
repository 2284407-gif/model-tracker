@echo off
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup-clipper.ps1"
echo.
echo Done. You can close this window.
pause
