# Farmer Card Studio — Windows 11 Setup Script (PowerShell)
$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

Write-Host "=== Farmer Card Studio | OpenNext Studio (Windows 11 Setup) ===" -ForegroundColor Green

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    Write-Host "ERROR: Python 3.11+ not found. Install Python 3.11 or 3.12 (64-bit) from python.org." -ForegroundColor Red
    exit 1
}

if (-not (Test-Path ".venv")) {
    Write-Host "Creating virtual environment (.venv)..."
    python -m venv .venv
}

$VenvPy = Join-Path $Root ".venv\Scripts\python.exe"
& $VenvPy -m pip install --upgrade pip
& $VenvPy -m pip install -r requirements-dev.txt
& $VenvPy -m pip install --no-deps -e .

# Optionally copy local Tesseract tessdata into assets\tessdata for offline bundling
$TessCandidates = @(
    "$env:ProgramFiles\Tesseract-OCR\tessdata",
    "${env:ProgramFiles(x86)}\Tesseract-OCR\tessdata",
    "$env:LOCALAPPDATA\Programs\Tesseract-OCR\tessdata"
)
foreach ($Dir in $TessCandidates) {
    if (Test-Path $Dir) {
        New-Item -ItemType Directory -Force -Path "$Root\assets\tessdata" | Out-Null
        foreach ($Lang in @("eng.traineddata", "ben.traineddata", "hin.traineddata", "osd.traineddata")) {
            $Src = Join-Path $Dir $Lang
            if (Test-Path $Src) {
                Copy-Item $Src -Destination "$Root\assets\tessdata\$Lang" -Force
            }
        }
        Write-Host "Copied available tessdata packs from $Dir" -ForegroundColor Cyan
        break
    }
}

Write-Host "`nRunning offline setup verification..." -ForegroundColor Green
& $VenvPy scripts\verify_setup.py
