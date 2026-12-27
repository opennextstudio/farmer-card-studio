# Farmer Card Studio — Windows 11 PyInstaller Build Script
$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$VenvPy = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPy)) {
    Write-Host "ERROR: Run scripts\setup_windows.ps1 first." -ForegroundColor Red
    exit 1
}

Write-Host "=== Running automated synthetic tests before build ===" -ForegroundColor Green
& $VenvPy -m pytest -q
if ($LASTEXITCODE -ne 0) {
    Write-Host "ERROR: Tests failed. Fix failures before packaging." -ForegroundColor Red
    exit 1
}

# Copy local Tesseract installation to tools\tesseract if desired for portable offline bundle
if ((-not (Test-Path "$Root\tools\tesseract\tesseract.exe")) -and (Test-Path "$env:ProgramFiles\Tesseract-OCR\tesseract.exe")) {
    Write-Host "Found system Tesseract-OCR. Copying runtime into tools\tesseract for portable bundle..." -ForegroundColor Cyan
    New-Item -ItemType Directory -Force -Path "$Root\tools\tesseract" | Out-Null
    Copy-Item "$env:ProgramFiles\Tesseract-OCR\*" "$Root\tools\tesseract\" -Recurse -Force
}

Write-Host "`n=== Building Windows distribution with PyInstaller ===" -ForegroundColor Green
& $VenvPy -m PyInstaller --clean --noconfirm farmer_card_studio.spec

Write-Host "`nBuild output: $Root\dist\FarmerCardStudio\FarmerCardStudio.exe" -ForegroundColor Green
Write-Host "Reminder: Do not place any customer PDFs or personal data inside dist\." -ForegroundColor Yellow
