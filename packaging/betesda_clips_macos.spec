# PyInstaller spec pro macOS — rode com scripts/build_macos.sh (build nativo,
# não há cross-compile: precisa rodar num Mac).
import sys
from pathlib import Path

block_cipher = None

PROJECT_ROOT = Path(SPECPATH).resolve().parent

# PyInstaller não segue os dylibs que o libmlx.dylib carrega via dlopen em
# runtime (ex: libjaccl.dylib), então precisam ser incluídos manualmente.
import mlx

MLX_LIB_DIR = Path(mlx.__file__).resolve().parent / "lib"
mlx_binaries = [
    (str(p), "mlx/lib") for p in MLX_LIB_DIR.iterdir() if p.is_file()
]

a = Analysis(
    [str(PROJECT_ROOT / "app" / "desktop_launcher.py")],
    pathex=[str(PROJECT_ROOT)],
    binaries=mlx_binaries,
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
        "mlx_whisper",
        "sentence_transformers",
        "cv2",
        "PIL",
        "alembic",
        "logging.config",
    ],
    hookspath=[],
    runtime_hooks=[],
    excludes=["faster_whisper", "ctranslate2"],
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
