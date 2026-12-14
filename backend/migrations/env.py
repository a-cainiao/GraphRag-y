"""Use the application connection so startup and the CLI share the same database."""
from alembic import context
from sqlalchemy import create_engine

from app.core.config import get_settings
from app.db.models import Base


def migrate(connection):
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()


existing = context.config.attributes.get("connection")
if existing is not None:
    migrate(existing)
else:
    engine = create_engine(get_settings().resolved_database_url)
    with engine.begin() as conn:
        migrate(conn)
    engine.dispose()
