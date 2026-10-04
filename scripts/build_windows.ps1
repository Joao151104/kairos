# Build do executável Windows. Rode num Windows (PyInstaller não faz cross-compile).
$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

python -m venv .venv-build-windows
& .\.venv-build-windows\Scripts\Activate.ps1

pip install --upgrade pip
pip install -r requirements.txt
pip install pyinstaller

Remove-Item -Recurse -Force -ErrorAction SilentlyContinue build, dist
pyinstaller packaging\betesda_clips_windows.spec

Write-Host ""
Write-Host "Build concluido: dist\BetesdaClips\BetesdaClips.exe"
