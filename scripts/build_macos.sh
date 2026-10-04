#!/usr/bin/env bash
# Build do executável macOS. Rode num Mac (PyInstaller não faz cross-compile).
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_ROOT"

python3 -m venv .venv-build-macos
source .venv-build-macos/bin/activate

pip install --upgrade pip
pip install -r requirements.txt
pip install pyinstaller

rm -rf build dist
pyinstaller packaging/betesda_clips_macos.spec

echo ""
echo "Build concluído: dist/BetesdaClips/BetesdaClips"
