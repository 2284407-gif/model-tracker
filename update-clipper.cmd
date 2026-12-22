@echo off
cd /d "%~dp0"
echo Downloading the latest version...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; $z=Join-Path $env:TEMP 'mt.zip'; $d=Join-Path $env:TEMP 'mt'; Invoke-WebRequest 'https://github.com/2284407-gif/model-tracker/archive/refs/heads/main.zip' -OutFile $z -UseBasicParsing; if (Test-Path $d) { Remove-Item $d -Recurse -Force }; Expand-Archive $z $d -Force; Copy-Item (Join-Path $d 'model-tracker-main\*') '%~dp0' -Recurse -Force; Get-ChildItem '%~dp0' -Recurse | Unblock-File; Write-Host 'Updated.'"
pause
