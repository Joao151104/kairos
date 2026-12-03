"""Roda o Alembic na subida do app. Bancos antigos, criados com create_all,
recebem stamp na revisão inicial antes do upgrade.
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
    logging.getLogger("alembic").setLevel(logging.WARNING)
    config = _alembic_config()
    tables = set(inspect(engine).get_table_names())
    if "videos" in tables and "alembic_version" not in tables:
        logger.warning("legacy_database_stamped", extra={"revision": INITIAL_REVISION})
        command.stamp(config, INITIAL_REVISION)
    command.upgrade(config, "head")
