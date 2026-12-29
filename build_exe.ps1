# Build standalone VaultSweep.exe using PyInstaller
$ErrorActionPreference = "Stop"

python -m PyInstaller `
    --noconfirm `
    --clean `
    --onefile `
    --windowed `
    --name VaultSweep `
    main.py

Write-Host "`nBuild complete: dist\VaultSweep.exe" -ForegroundColor Green
