# Refreshes the vendored snapshot of OctoTap's pure models (keys.py, models.py) from a sibling checkout.
# Usage: powershell -NoProfile -File .\scripts\sync-octotap.ps1 [-Source ..\OctoTap]
param([string]$Source = "..\OctoTap")
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
$vendor = "src\reefkit_bridge\connectors\octotap\vendor"
$package = Join-Path $Source "src\octotap"
$version = (Select-String -Path (Join-Path $package "__init__.py") -Pattern '__version__ = "(.+)"').Matches[0].Groups[1].Value
$header = "# Vendored snapshot of OctoTap $version (MIT) src/octotap/{0}.py -- do not edit; run scripts/sync-octotap.ps1."
$keys = [IO.File]::ReadAllText((Resolve-Path (Join-Path $package "keys.py")))
$models = [IO.File]::ReadAllText((Resolve-Path (Join-Path $package "models.py"))).Replace("from . import keys`n", "from . import octotap_keys as keys`n")
[IO.File]::WriteAllText((Join-Path $vendor "octotap_keys.py"), ($header -f "keys") + "`n" + $keys, [Text.UTF8Encoding]::new($false))
[IO.File]::WriteAllText((Join-Path $vendor "octotap_models.py"), ($header -f "models") + "`n" + $models, [Text.UTF8Encoding]::new($false))
Write-Host "Vendored OctoTap $version. Run the tests: the contract test compares both files with the sources."
