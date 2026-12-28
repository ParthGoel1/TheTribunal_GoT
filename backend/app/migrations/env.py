import os

from alembic import context

from app.database import connect

given = context.config.attributes.get("engine")
if given is not None:
    url = given.url.render_as_string(hide_password=False)
else:
    url = os.environ.get("TRIBUNAL_DATABASE_URL")
    if not url:
        raise SystemExit("Set TRIBUNAL_DATABASE_URL to the database to migrate.")
engine = connect(url, limited=False)

with engine.connect() as connection:
    context.configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()
