# Builds the single-file executable, the portable ZIP and SHA256SUMS.txt in .\release\.
# Usage: powershell -NoProfile -File .\scripts\build_windows.ps1
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
$python = ".\.venv\Scripts\python.exe"
$version = (& $python -c "import reefkit_tools; print(reefkit_tools.__version__)").Trim()
$name = "ReefKitTools-v$version-win64"

Remove-Item -Recurse -Force build, dist, release -ErrorAction SilentlyContinue
& $python -m PyInstaller --noconfirm --clean --onefile --console --name reefkit-tools --specpath build `
    --paths src --collect-submodules reefkit_tools --collect-submodules mcp.server --collect-submodules mcp.client --collect-submodules mcp.shared `
    --copy-metadata mcp --copy-metadata mcp_types `
    packaging\entry.py
if ($LASTEXITCODE) { exit $LASTEXITCODE }

New-Item -ItemType Directory release | Out-Null
Copy-Item dist\reefkit-tools.exe release\
Copy-Item README.md, LICENSE -Destination release\ -ErrorAction SilentlyContinue
Compress-Archive -Path release\* -DestinationPath "release\$name.zip"
$hash = (Get-FileHash "release\$name.zip" -Algorithm SHA256).Hash.ToLower()
# LF line endings and ASCII, as the ReefKit launcher expects (docs/conventions-releases.md).
[IO.File]::WriteAllText("release\SHA256SUMS.txt", "$hash  $name.zip`n", [Text.Encoding]::ASCII)
Write-Host "Built release\$name.zip"
