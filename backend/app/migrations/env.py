import os

from alembic import context

from app.database import connect

engine = context.config.attributes.get("engine")
if engine is None:
    url = os.environ.get("TRIBUNAL_DATABASE_URL")
    if not url:
        raise SystemExit("Set TRIBUNAL_DATABASE_URL to the database to migrate.")
    engine = connect(url)

with engine.connect() as connection:
    context.configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()
