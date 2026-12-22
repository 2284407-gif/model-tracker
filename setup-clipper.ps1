# One-time setup of the interview clipper on Windows: double-click install-clipper.cmd
# (or: powershell -ExecutionPolicy Bypass -File .\setup-clipper.ps1)
$ErrorActionPreference = "Continue"
Get-ChildItem -Recurse | Unblock-File  # files from a downloaded zip are marked as unsafe
Set-Location $PSScriptRoot

foreach ($id in "Python.Python.3.12", "Gyan.FFmpeg", "DenoLand.Deno") {
    Write-Host "Installing $id ..."
    winget install -e --id $id --silent --accept-source-agreements --accept-package-agreements
    if ($LASTEXITCODE -ne 0 -and $LASTEXITCODE -ne -1978335189) { Write-Host "  (winget exit $LASTEXITCODE, maybe already installed)" }
}
$env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" +
            [Environment]::GetEnvironmentVariable("Path", "User") + ";" +
            "$env:LOCALAPPDATA\Microsoft\WinGet\Links"

py -3.12 -m pip install --upgrade pip
py -3.12 -m pip install -r requirements.txt anthropic "yt-dlp[default]"

if (-not (Test-Path clipper.env)) {
    @"
TELEGRAM_BOT_TOKEN=
TELEGRAM_CHAT_ID=
ANTHROPIC_API_KEY=
"@ | Set-Content -Encoding UTF8 clipper.env
    Write-Host "Fill in clipper.env (same values as the GitHub secrets), then save and close Notepad."
    notepad clipper.env | Out-Null
}

$pyw = (py -3.12 -c "import sys,os;print(os.path.join(os.path.dirname(sys.executable),'pythonw.exe'))").Trim()
$launcher = Join-Path $PSScriptRoot "clipper_run.pyw"
schtasks /Create /F /SC MINUTE /MO 10 /TN "Anika Interview Clipper" /TR "`"$pyw`" `"$launcher`"" | Out-Null
Write-Host "Scheduled every 10 minutes. First run now (records what is already out):"
& $pyw $launcher
Start-Sleep -Seconds 20
Get-Content clipper.log -Tail 5
