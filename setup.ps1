$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Test-Path ".\.venv\Scripts\python.exe")) {
    py -3 -m venv .venv
}

& ".\.venv\Scripts\python.exe" -m pip install --upgrade pip
& ".\.venv\Scripts\python.exe" -m pip install -e ".\backend[dev]"

Write-Host ""
Write-Host "GoldDesign setup completed." -ForegroundColor Green
Write-Host "Run .\run_server.bat to start the local application."
