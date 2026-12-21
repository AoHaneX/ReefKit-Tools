# Lint and test. Usage: powershell -NoProfile -File .\scripts\check.ps1 [-Fast]
param([switch]$Fast)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
$python = ".\.venv\Scripts\python.exe"
& $python -m ruff check .
if ($LASTEXITCODE) { exit $LASTEXITCODE }
& $python -m ruff format --check .
if ($LASTEXITCODE) { exit $LASTEXITCODE }
if ($Fast) { & $python -m pytest -q -m "not e2e" } else { & $python -m pytest -q }
exit $LASTEXITCODE
