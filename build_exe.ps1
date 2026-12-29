# Build standalone VaultSweep.exe (v2.0.0) with custom icon and bundled WebView2 UI
$ErrorActionPreference = "Stop"

python -m PyInstaller `
    --noconfirm `
    --clean `
    --onefile `
    --windowed `
    --name VaultSweep `
    --icon "assets\icon.ico" `
    --add-data "assets;assets" `
    --add-data "vaultsweep\web;vaultsweep\web" `
    main.py

Write-Host "`nBuild complete: dist\VaultSweep.exe" -ForegroundColor Green
