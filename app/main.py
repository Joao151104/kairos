from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.events import router as events_router
from app.api.jobs import router as jobs_router
from app.api.videos import router as videos_router
from app.config import get_settings
from app.logging_config import setup_logging

setup_logging()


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


app = FastAPI(title="Kairos", version="0.2.0", lifespan=lifespan)
app.include_router(videos_router)
app.include_router(jobs_router)
app.include_router(events_router)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/", include_in_schema=False)
def root():
    # Só API: o frontend (React) é um serviço separado — ver frontend/.
    return {"name": "Kairos API", "docs": "/docs"}
