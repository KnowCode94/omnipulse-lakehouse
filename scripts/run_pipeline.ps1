# One-command Windows runner for OmniPulse Lakehouse
$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
$env:PYTHONPATH = Join-Path $Root "src"

$Python = if (Test-Path "C:\Users\91949\anaconda3\python.exe") {
    $env:PATH = "C:\Users\91949\anaconda3\Library\bin;C:\Users\91949\anaconda3\Scripts;C:\Users\91949\anaconda3;" + $env:PATH
    "C:\Users\91949\anaconda3\python.exe"
} else {
    "python"
}

Write-Host "==> Running OmniPulse End-to-End Lakehouse Pipeline..." -ForegroundColor Cyan
& $Python -m omnipulse.pipeline run

Write-Host "`n==> Running Automated Test Suite (pytest)..." -ForegroundColor Cyan
& $Python -m pytest -v

Write-Host "`n==> Open reports\dashboard.html in your browser to view the interactive portal!" -ForegroundColor Green
