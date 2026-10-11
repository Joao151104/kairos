"""Ambiente isolado para os testes: banco SQLite e storage temporários,
worker de jobs desligado (a fila é processada de forma síncrona com
`process_available`) e as migrations reais do Alembic aplicadas na subida."""

import os
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="betesda-tests-"))
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP / 'test.db'}"
os.environ["STORAGE_DIR"] = str(_TMP / "storage")
os.environ["JOBS_WORKER_ENABLED"] = "false"
os.environ["AUTO_MIGRATE"] = "true"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Job, Segment, Transcript, Video  # noqa: E402


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as test_client:  # dispara o lifespan → migrations
        yield test_client


@pytest.fixture
def db(client):
    session = SessionLocal()
    yield session
    session.rollback()
    for model in (Job, Segment, Transcript, Video):
        session.query(model).delete()
    session.commit()
    session.close()
