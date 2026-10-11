# PyInstaller spec pro Windows — rode com scripts/build_windows.ps1 (build
# nativo, não há cross-compile: precisa rodar num Windows).
import sys
from pathlib import Path

block_cipher = None

PROJECT_ROOT = Path(SPECPATH).resolve().parent

a = Analysis(
    [str(PROJECT_ROOT / "app" / "desktop_launcher.py")],
    pathex=[str(PROJECT_ROOT)],
    binaries=[],
    datas=[
        (str(PROJECT_ROOT / "frontend"), "frontend"),
        (str(PROJECT_ROOT / "prompts"), "prompts"),
        (str(PROJECT_ROOT / "alembic"), "alembic"),
        (str(PROJECT_ROOT / "app" / "assets"), "app/assets"),
    ],
    hiddenimports=[
        "uvicorn.logging",
        "uvicorn.loops.auto",
        "uvicorn.protocols.http.auto",
        "uvicorn.protocols.websockets.auto",
        "uvicorn.lifespan.on",
        "faster_whisper",
        "ctranslate2",
        "sentence_transformers",
        "cv2",
        "PIL",
        "alembic",
        "logging.config",
    ],
    hookspath=[],
    runtime_hooks=[],
    excludes=["mlx_whisper", "mlx"],
    cipher=block_cipher,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="BetesdaClips",
    debug=False,
    strip=False,
    upx=False,
    console=True,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    name="BetesdaClips",
)
