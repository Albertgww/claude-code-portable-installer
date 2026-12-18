# Builds dist\ClaudePortable.exe on Windows.
# Usage (PowerShell, from the repo folder):   .\build.ps1
# Optional: .\build.ps1 -Python "py -3.13"   to pick an interpreter.
param(
    [string]$Python = "py -3",
    [switch]$SkipTests
)
# Native tools write progress to stderr; failures are detected via $LASTEXITCODE.
$ErrorActionPreference = "Continue"
Set-Location -LiteralPath $PSScriptRoot

$venv = Join-Path $PSScriptRoot ".venv-build"
if (-not (Test-Path (Join-Path $venv "Scripts\python.exe"))) {
    Write-Host "Creating build virtual environment..."
    $parts = @($Python.Split(" ", [StringSplitOptions]::RemoveEmptyEntries))
    $extra = @($parts | Select-Object -Skip 1)
    & $parts[0] @extra -m venv $venv
    if ($LASTEXITCODE -ne 0) { throw "Could not create venv with '$Python'." }
}
$py = Join-Path $venv "Scripts\python.exe"

& $py -m pip install --upgrade pip --quiet
& $py -m pip install -r requirements-build.txt --quiet
if ($LASTEXITCODE -ne 0) { throw "pip install failed." }

& $py -c "import tkinter" ; if ($LASTEXITCODE -ne 0) { throw "This Python has no tkinter. Install Python from python.org with Tcl/Tk." }

& $py assets\make_icon.py
if ($LASTEXITCODE -ne 0) { throw "Icon generation failed." }

if (-not $SkipTests) {
    & $py -m pytest -q
    if ($LASTEXITCODE -ne 0) { throw "Tests failed." }
}

& $py -m PyInstaller --clean --noconfirm ClaudePortable.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed." }

$exe = Join-Path $PSScriptRoot "dist\ClaudePortable.exe"
$hash = (Get-FileHash $exe -Algorithm SHA256).Hash
"$hash  ClaudePortable.exe" | Out-File -Encoding ascii (Join-Path $PSScriptRoot "dist\ClaudePortable.exe.sha256")
Write-Host ""
Write-Host "Built $exe"
Write-Host "SHA256 $hash"
