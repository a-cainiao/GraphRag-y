"""数据库引擎与会话。

引擎在应用启动（或测试初始化）时通过 init_db_engine() 创建，
get_db() 作为 FastAPI 依赖按请求发放会话。

SQLite 约束（必须遵守，多进程会破坏一致性）：
- WAL + busy_timeout=5s + 外键开启
- 应用必须单 worker 运行
"""

from collections.abc import Generator
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.engine import Engine

from app.core.config import get_settings


class Base(DeclarativeBase):
    """全部 ORM 模型的基类。"""


_engine: Engine | None = None
_SessionLocal: sessionmaker[Session] | None = None


def init_db_engine(url: str | None = None) -> Engine:
    """创建引擎；SQLite 时确保父目录存在并挂 PRAGMA。重复调用会替换旧引擎。"""
    global _engine, _SessionLocal
    resolved = url or get_settings().resolved_database_url
    if resolved.startswith("sqlite"):
        path_part = resolved[len("sqlite:///"):]
        if path_part and path_part != ":memory:":
            Path(path_part).parent.mkdir(parents=True, exist_ok=True)

    connect_args = {"check_same_thread": False} if resolved.startswith("sqlite") else {}
    engine = create_engine(resolved, connect_args=connect_args, pool_pre_ping=True)

    if resolved.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def _sqlite_pragma(dbapi_conn, _record):  # noqa: ANN001
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA busy_timeout=5000")
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    _engine = engine
    # autoflush 保持默认 True：归并事务内“先查后插”需要看见本事务的未提交对象
    _SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
    return engine


def get_engine() -> Engine:
    if _engine is None:
        raise RuntimeError("数据库引擎未初始化，请先调用 init_db_engine()")
    return _engine


def session_factory() -> sessionmaker[Session]:
    if _SessionLocal is None:
        raise RuntimeError("数据库引擎未初始化，请先调用 init_db_engine()")
    return _SessionLocal


def get_db() -> Generator[Session, None, None]:
    """FastAPI 依赖：按请求发放会话，结束自动关闭。"""
    db = session_factory()()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
