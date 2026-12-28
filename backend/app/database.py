"""PostgreSQL connection and migrations.

Nothing here may wait without a limit. PostgreSQL ends its own slow work, and the client stops
waiting a little later in case PostgreSQL can't answer at all. docs/database.md explains the values.
"""

import logging
from pathlib import Path
from typing import Any, Literal

import psycopg
from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, create_engine, event, make_url
from sqlalchemy.exc import SQLAlchemyError

logger = logging.getLogger(__name__)

MIGRATIONS = Path(__file__).parent / "migrations"

CONNECT_SECONDS = 3
POOL_SECONDS = 5
# Longer than any limit in SERVER_LIMITS that applies to a single statement.
CLIENT_SECONDS = 8
SERVER_LIMITS = {
    "statement_timeout": "5s",
    "lock_timeout": "3s",
    "idle_in_transaction_session_timeout": "15s",
}
# Budget decisions must see what others committed while they waited, whatever the server's default
# is. PostgreSQL refuses them otherwise (see migration 0007).
ISOLATION = {"default_transaction_isolation": "read committed"}
# A migration may take long, but it must not queue behind a lock while blocking everyone else.
MIGRATION_LIMITS = {"lock_timeout": "10s"}
# How PostgreSQL notices that this app has vanished, so that it releases the locks of its trials.
SERVER_KEEPALIVE = {
    "tcp_keepalives_idle": "30",
    "tcp_keepalives_interval": "10",
    "tcp_keepalives_count": "3",
}
# How this app notices that PostgreSQL has vanished. tcp_user_timeout works only on Linux.
CLIENT_KEEPALIVE = {
    "keepalives_idle": 30,
    "keepalives_interval": 10,
    "keepalives_count": 3,
    "tcp_user_timeout": CLIENT_SECONDS * 1000,
}


class LimitedConnection(psycopg.Connection[Any]):
    """Gives up on a server that is connected but doesn't answer, which no server limit covers."""

    def wait(self, gen: Any, interval: float = 0.1, timeout: float | None = None) -> Any:
        try:
            return super().wait(gen, interval, CLIENT_SECONDS if timeout is None else timeout)
        except psycopg.OperationalError as error:
            if error.sqlstate is None:  # Not a reply from PostgreSQL: no answer, or cut off.
                self.close()  # Its state is unknown, so it can't be used again.
            raise


def connect(url: str, limited: bool = True) -> Engine:
    """Create an engine without connecting. Parameters are kept out of logs and errors.

    Only migrations use `limited=False`, because one may rightly take longer than a request.
    """
    parsed = make_url(url)
    if parsed.drivername in {"postgres", "postgresql"}:
        parsed = parsed.set(drivername="postgresql+psycopg")
    engine = create_engine(
        parsed,
        pool_pre_ping=True,
        pool_timeout=POOL_SECONDS,
        hide_parameters=True,
        connect_args={"connect_timeout": CONNECT_SECONDS, **CLIENT_KEEPALIVE},
    )
    limits = (SERVER_LIMITS if limited else MIGRATION_LIMITS) | SERVER_KEEPALIVE | ISOLATION
    settings = "; ".join(f"SET {name} = '{value}'" for name, value in limits.items())
    kind = LimitedConnection if limited else psycopg.Connection

    @event.listens_for(engine, "do_connect")
    def open_connection(_dialect: Any, _record: Any, args: Any, options: Any) -> Any:
        connection = kind.connect(*args, **options)
        connection.execute(settings)
        connection.commit()
        return connection

    return engine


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
