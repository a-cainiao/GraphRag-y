"""Bootstrap empty stores, or back up and migrate an existing single-worker store."""
from datetime import datetime, timezone
from pathlib import Path
import sqlite3

from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import inspect
from sqlalchemy.engine import Engine

from app.core.logging import get_logger
from app.db.models import Base

logger = get_logger(__name__)


def migrate(engine: Engine) -> None:
    config = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
    head = ScriptDirectory.from_config(config).get_current_head()
    with engine.connect() as conn:
        current = MigrationContext.configure(conn).get_current_revision()
        if current == head:
            return
        empty = not (set(inspect(conn).get_table_names()) & set(Base.metadata.tables))
        conn.commit()
        config.attributes["connection"] = conn
        if empty:
            with conn.begin():
                Base.metadata.create_all(conn)
                command.stamp(config, head)
            return
        if engine.dialect.name == "sqlite":
            path = engine.url.database
            if path and path != ":memory:":
                stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
                backup = Path(path + "." + stamp + ".bak")
                target = sqlite3.connect(backup)
                try:
                    conn.connection.driver_connection.backup(target)
                    if target.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                        raise RuntimeError("迁移前备份校验失败")
                finally:
                    target.close()
                logger.info("迁移前备份完成 %s", backup)
            # Python sqlite3 默认不为 DDL 开启事务。
            conn.exec_driver_sql("BEGIN IMMEDIATE")
        try:
            command.upgrade(config, "head")
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
