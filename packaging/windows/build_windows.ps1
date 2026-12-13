# =============================================================================
# Trading Matrix Pro — Automated Windows Build Script (PyInstaller + Inno Setup)
# Output: dist\installers\TradingMatrixPro-Setup-Windows-x64.exe
# =============================================================================
$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
Set-Location $RepoRoot

Write-Host "=== [1/5] Preparing Isolated Build Environment ===" -ForegroundColor Cyan
if (-not (Test-Path ".build-venv\Scripts\python.exe")) {
    python -m venv .build-venv
}
$Py = Join-Path $RepoRoot ".build-venv\Scripts\python.exe"

& $Py -m pip install --upgrade pip wheel
& $Py -m pip install -r requirements.txt "pyinstaller>=6.10.0"

Write-Host "=== [2/5] Vendoring Frontend Assets ===" -ForegroundColor Cyan
& $Py packaging\fetch_vendor_assets.py

Write-Host "=== [3/5] Freezing Application with PyInstaller ===" -ForegroundColor Cyan
if (Test-Path "build") { Remove-Item -Recurse -Force "build" }
if (Test-Path "dist\TradingMatrixPro") { Remove-Item -Recurse -Force "dist\TradingMatrixPro" }

& $Py -m PyInstaller --clean --noconfirm TradingMatrixPro.spec

$FrozenExe = Join-Path $RepoRoot "dist\TradingMatrixPro\TradingMatrixPro.exe"
if (-not (Test-Path $FrozenExe)) {
    throw "PyInstaller failed: $FrozenExe was not produced."
}
Write-Host "Frozen executable verified: $FrozenExe" -ForegroundColor Green

# Optional Authenticode signing if WINDOWS_PFX_PATH & WINDOWS_PFX_PASSWORD are provided
if ($env:WINDOWS_PFX_PATH -and (Test-Path $env:WINDOWS_PFX_PATH)) {
    Write-Host "=== Signing Executable with signtool ===" -ForegroundColor Cyan
    signtool sign /fd SHA256 /f $env:WINDOWS_PFX_PATH /p $env:WINDOWS_PFX_PASSWORD /tr http://timestamp.digicert.com /td SHA256 $FrozenExe
}

Write-Host "=== [4/5] Building Windows Installer (.exe) with Inno Setup 6 ===" -ForegroundColor Cyan
$IsccCandidates = @(
    "iscc.exe",
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "${env:ProgramFiles}\Inno Setup 6\ISCC.exe",
    "${env:LOCALAPPDATA}\Programs\Inno Setup 6\ISCC.exe"
)
$Iscc = $null
foreach ($c in $IsccCandidates) {
    if (Get-Command $c -ErrorAction SilentlyContinue) {
        $Iscc = (Get-Command $c).Source
        break
    }
    if (Test-Path $c) {
        $Iscc = $c
        break
    }
}
if (-not $Iscc) {
    throw "Inno Setup 6 (ISCC.exe) was not found. Install via: winget install JRSoftware.InnoSetup"
}

New-Item -ItemType Directory -Force -Path "dist\installers" | Out-Null
& $Iscc "packaging\windows\installer.iss"

$SetupExe = Join-Path $RepoRoot "dist\installers\TradingMatrixPro-Setup-Windows-x64.exe"
if (-not (Test-Path $SetupExe)) {
    throw "Inno Setup failed: $SetupExe was not produced."
}

if ($env:WINDOWS_PFX_PATH -and (Test-Path $env:WINDOWS_PFX_PATH)) {
    signtool sign /fd SHA256 /f $env:WINDOWS_PFX_PATH /p $env:WINDOWS_PFX_PASSWORD /tr http://timestamp.digicert.com /td SHA256 $SetupExe
}

$SizeMB = [Math]::Round((Get-Item $SetupExe).Length / 1MB, 2)
Write-Host "=== [5/5] SUCCESS: $SetupExe ($SizeMB MB) ===" -ForegroundColor Green
