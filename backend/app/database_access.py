"""The limited PostgreSQL account of the running app.

The administrator's account owns the tables, so it could change the rules that protect records and
the budget. It is used only from the owner's computer. The app gets an account of its own that can
read and write trials, but can't create reviewers, change codes or raise the budget.
"""

import secrets

from sqlalchemy import Connection, Engine, text

from app.database import upgrade

APP_ROLE = "tribunal_app"
# Every table and view, so that a new one can't be forgotten: a test compares this with the schema.
RIGHTS = {
    "alembic_version": "SELECT",
    "snapshots": "SELECT, INSERT",
    "trials": "SELECT, INSERT, UPDATE",
    "role_executions": "SELECT, INSERT, UPDATE",
    "model_calls": "SELECT, INSERT, UPDATE",
    "call_addenda": "SELECT, INSERT",
    "human_judgments": "SELECT, INSERT, UPDATE",
    "sessions": "SELECT, INSERT, DELETE",
    # Starting a trial locks the reviewer's row, which PostgreSQL allows only with the right to
    # update some column. This one decides nothing.
    "reviewers": "SELECT, UPDATE (created_at)",
    "access_codes": "SELECT",
    "inference_budgets": "SELECT",
    "call_costs": "SELECT",
    "trial_commitments": "SELECT",
}


def prepare(administrator: Engine) -> bool:
    """Apply the migrations and give the app's account exactly RIGHTS. Safe to repeat.

    Returns whether the account is new. Such an account can't sign in before it has a password.
    """
    upgrade(administrator)
    with administrator.begin() as connection:
        known = connection.execute(
            text("SELECT 1 FROM pg_roles WHERE rolname = :name"), {"name": APP_ROLE}
        ).first()
        role, database = _quoted(connection, APP_ROLE), _quoted(connection, _database(connection))
        if not known:
            connection.execute(text(f"CREATE ROLE {role} LOGIN CONNECTION LIMIT 30"))
        for statement in (
            f"REVOKE CREATE, TEMPORARY ON DATABASE {database} FROM PUBLIC",
            "REVOKE CREATE ON SCHEMA public FROM PUBLIC",
            f"REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {role}",
            f"GRANT CONNECT ON DATABASE {database} TO {role}",
            f"GRANT USAGE ON SCHEMA public TO {role}",
            *(f"GRANT {rights} ON {table} TO {role}" for table, rights in RIGHTS.items()),
        ):
            connection.execute(text(statement))
    return known is None


def set_app_password(administrator: Engine) -> str:
    """Give the app's account a new random password and return it. The old one stops working for
    new connections."""
    password = secrets.token_urlsafe(32)
    with administrator.begin() as connection:
        driver = connection.connection.driver_connection
        assert driver is not None
        # Only a hash is sent, because PostgreSQL may log statements.
        hashed = driver.pgconn.encrypt_password(
            password.encode(), APP_ROLE.encode(), b"scram-sha-256"
        ).decode()
        role = _quoted(connection, APP_ROLE)
        connection.exec_driver_sql(f"ALTER ROLE {role} PASSWORD '{hashed}'")
    return password


def _database(connection: Connection) -> str:
    return connection.execute(text("SELECT current_database()")).scalar_one()


def _quoted(connection: Connection, name: str) -> str:
    return connection.dialect.identifier_preparer.quote(name)
