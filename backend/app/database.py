"""PostgreSQL connection and migrations."""

import logging
from pathlib import Path
from typing import Literal

from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, create_engine, make_url
from sqlalchemy.exc import SQLAlchemyError

logger = logging.getLogger(__name__)

MIGRATIONS = Path(__file__).parent / "migrations"


def connect(url: str) -> Engine:
    """Create an engine without connecting. Parameters are kept out of logs and errors."""
    parsed = make_url(url)
    if parsed.drivername in {"postgres", "postgresql"}:
        parsed = parsed.set(drivername="postgresql+psycopg")
    return create_engine(
        parsed, pool_pre_ping=True, hide_parameters=True, connect_args={"connect_timeout": 3}
    )


def upgrade(engine: Engine) -> None:
    """Apply every migration that this database does not have yet."""
    config = _alembic_config()
    config.attributes["engine"] = engine
    command.upgrade(config, "head")


def storage_status(engine: Engine) -> Literal["ready", "needs_migration", "unavailable"]:
    try:
        with engine.connect() as connection:
            current = MigrationContext.configure(connection).get_current_revision()
    except SQLAlchemyError as error:
        # The message can name the host or user, so record only the type.
        logger.warning("Database unavailable: %s", type(error).__name__)
        return "unavailable"
    head = ScriptDirectory.from_config(_alembic_config()).get_current_head()
    return "ready" if current == head else "needs_migration"


def _alembic_config() -> Config:
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS))
    return config
