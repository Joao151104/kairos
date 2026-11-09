"""Aplica as migrations do Alembic programaticamente — usado na subida do app
(no lifespan do FastAPI), para que bancos de quem já usa o app ganhem
as tabelas/colunas novas sem passo manual.

Bancos antigos (das primeiras versões) foram criados com `Base.metadata.create_all`
(sem tabela `alembic_version`): esses são marcados ("stamp") na revisão
inicial, que corresponde exatamente ao schema que o create_all gerava, e
então atualizados normalmente.
"""

import logging

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

from app.config import PROJECT_ROOT, get_settings
from app.database import engine

logger = logging.getLogger(__name__)

INITIAL_REVISION = "3689283f1dce"


def _alembic_config() -> Config:
    config = Config()
    config.set_main_option("script_location", str(PROJECT_ROOT / "alembic"))
    config.set_main_option("sqlalchemy.url", get_settings().database_url)
    return config


def upgrade_database() -> None:
    logging.getLogger("alembic").setLevel(logging.WARNING)  # menos ruído na subida
    config = _alembic_config()
    tables = set(inspect(engine).get_table_names())
    if "videos" in tables and "alembic_version" not in tables:
        logger.warning("legacy_database_stamped", extra={"revision": INITIAL_REVISION})
        command.stamp(config, INITIAL_REVISION)
    command.upgrade(config, "head")
