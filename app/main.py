from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.api.videos import router as videos_router
from app.config import _bundle_dir
from app.logging_config import setup_logging

setup_logging()

FRONTEND_DIR = _bundle_dir() / "frontend"

app = FastAPI(title="Betesda Clips Pipeline", version="0.1.0")
app.include_router(videos_router)


@app.get("/health")
def health():
    return {"status": "ok"}


# Frontend estático (SPA sem build step) — montado por último e na raiz, então só
# entra em jogo depois que nenhuma rota de API acima bateu. Os vídeos em si são
# servidos via GET /videos/{id}/file (lê direto do file_path salvo no banco,
# que pode estar fora do projeto — ver POST /videos/pick).
if FRONTEND_DIR.is_dir():
    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
