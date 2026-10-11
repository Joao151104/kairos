from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.api.events import router as events_router
from app.api.jobs import router as jobs_router
from app.api.videos import router as videos_router
from app.config import _bundle_dir, get_settings
from app.logging_config import setup_logging

setup_logging()

FRONTEND_DIR = _bundle_dir() / "frontend"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    if settings.auto_migrate:
        from app.migrations import upgrade_database

        upgrade_database()

    worker = None
    if settings.jobs_worker_enabled:
        from app.jobs.worker import JobWorker

        worker = JobWorker()
        worker.start()
    try:
        yield
    finally:
        if worker is not None:
            worker.stop()


app = FastAPI(title="Betesda Clips", version="0.2.0", lifespan=lifespan)
app.include_router(videos_router)
app.include_router(jobs_router)
app.include_router(events_router)


@app.get("/health")
def health():
    return {"status": "ok"}


# Frontend estático (SPA sem build step) — montado por último e na raiz, então só
# entra em jogo depois que nenhuma rota de API acima bateu. Os vídeos em si são
# servidos via GET /videos/{id}/file (lê direto do file_path salvo no banco,
# que pode estar fora do projeto — ver POST /videos/pick).
if FRONTEND_DIR.is_dir():
    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
