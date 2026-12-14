"""启动迁移仅使用临时 SQLite。验证旧记录、备份、重复启动与失败回滚。"""

from contextlib import closing
from pathlib import Path
import sqlite3

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app.core.config import get_settings
from app.db.models import Base
from app.main import create_app
from conftest import BACKEND_DIR


@pytest.fixture
def old_database(app_env):
    settings = get_settings()
    settings.data_path.mkdir(parents=True, exist_ok=True)
    engine = create_engine(settings.resolved_database_url)
    path = Path(engine.url.database)
    try:
        Base.metadata.create_all(engine)
        # 复现无 alembic_version 的旧库。独立于 downgrade，用于验证两个方向。
        with engine.begin() as conn:
            conn.exec_driver_sql("DROP TABLE relation_evidence")
            conn.exec_driver_sql("DROP TABLE runtime_settings")
            conn.exec_driver_sql("DROP INDEX ix_conversations_owner_hash")
            conn.exec_driver_sql("ALTER TABLE conversations DROP COLUMN owner_hash")
            conn.exec_driver_sql("ALTER TABLE messages DROP COLUMN status")
            conn.exec_driver_sql(
                "INSERT INTO conversations (id, title, created_at) VALUES (11, '旧会话', CURRENT_TIMESTAMP)"
            )
            conn.exec_driver_sql(
                "INSERT INTO messages (id, conversation_id, role, content, low_confidence, created_at) "
                "VALUES (?, 11, ?, ?, 0, CURRENT_TIMESTAMP)",
                [(21, "user", "旧问题"), (22, "assistant", "旧回答"), (23, "assistant", "")],
            )
    finally:
        engine.dispose()
    return path


def _assert_legacy(path):
    with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)) as db:
        assert db.execute("PRAGMA quick_check").fetchone() == ("ok",)
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        assert "owner_hash" not in {c[1] for c in db.execute("PRAGMA table_info(conversations)")}
        assert "status" not in {c[1] for c in db.execute("PRAGMA table_info(messages)")}
        tables = {t[0] for t in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert not tables.intersection({"relation_evidence", "runtime_settings"})
        assert db.execute("SELECT id, title FROM conversations").fetchall() == [(11, "旧会话")]
        assert db.execute("SELECT id, content FROM messages ORDER BY id").fetchall() == [
            (21, "旧问题"), (22, "旧回答"), (23, ""),
        ]


def _start_and_check(path):
    with TestClient(create_app()) as client:
        # 旧会话不能自动归属于启动后的第一个访客。
        assert client.get("/api/conversations").json() == []
        assert client.get("/api/conversations/11").status_code == 404
        with closing(sqlite3.connect(path)) as db:
            assert db.execute("SELECT title, owner_hash FROM conversations").fetchall() == [("旧会话", None)]
            assert db.execute("SELECT id, content, status FROM messages ORDER BY id").fetchall() == [
                (21, "旧问题", "complete"), (22, "旧回答", "complete"), (23, "", "cancelled"),
            ]
            assert db.execute("SELECT count(*) FROM relation_evidence").fetchone() == (0,)
            assert db.execute("SELECT count(*) FROM alembic_version").fetchone() == (1,)


def test_startup_backs_up_once_and_preserves_legacy_rows(old_database):
    path = old_database
    _start_and_check(path)
    backup, = path.parent.glob(path.name + ".*.bak")
    _assert_legacy(backup)
    _start_and_check(path)
    assert list(path.parent.glob(path.name + ".*.bak")) == [backup]


def test_downgrade_and_reapply(old_database):
    _start_and_check(old_database)
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    command.downgrade(config, "base")
    _assert_legacy(old_database)
    _start_and_check(old_database)


def test_failed_migration_rolls_back_ddl_and_data(old_database, monkeypatch):
    upgrade = command.upgrade

    def fail_after_upgrade(config, revision):
        upgrade(config, revision)
        raise RuntimeError("模拟提交前中断")

    with monkeypatch.context() as patch:
        patch.setattr(command, "upgrade", fail_after_upgrade)
        with pytest.raises(RuntimeError, match="模拟提交前中断"):
            with TestClient(create_app()):
                pytest.fail("迁移失败后不应进入服务状态")
    _assert_legacy(old_database)
    _start_and_check(old_database)
