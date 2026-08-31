"""应用入口：create_app + lifespan。

启动顺序（lifespan）：
init_db（建引擎/建表）→ 僵尸 job 恢复 → 加载图/向量内存态 → AUTO_SEED 扫描 docs/

注意：必须单 worker 运行（uvicorn 默认即单 worker）。
"""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app import __version__
from app.core.config import Settings, get_settings
from app.core.logging import get_logger, setup_logging
from app.db import base as db_base
from app.db.models import Base

logger = get_logger(__name__)


def _recover_zombie_jobs(sessionmaker_) -> int:
    """把上次进程退出时遗留的 pending/running 任务标记为 failed（可重新发起）。"""
    db = sessionmaker_()
    try:
        result = db.execute(
            text(
                "UPDATE ingestion_jobs SET status='failed', error='服务重启，任务中断，可重新发起' "
                "WHERE status IN ('pending','running')"
            )
        )
        db.commit()
        return result.rowcount or 0
    finally:
        db.close()


async def seed_docs_if_needed(settings: Settings) -> None:  # P3 实现
    """AUTO_SEED=true 时扫描 seed_docs_dir，为新增文档建立摄取任务。"""
    from app.services.ingestion import scan_seed_docs

    created, skipped, _jobs = await scan_seed_docs(wait=False)
    if created:
        logger.info("AUTO_SEED：发现 %d 个新文档，已创建摄取任务", created)
    elif skipped:
        logger.info("AUTO_SEED：%d 个文档已存在，跳过", skipped)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings: Settings = app.state.settings
    setup_logging(settings.app_debug)

    # 1) 数据库
    engine = db_base.init_db_engine(settings.resolved_database_url)
    settings.data_path.mkdir(parents=True, exist_ok=True)
    settings.uploads_path.mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(engine)
    sessionmaker_ = db_base.session_factory()  # sessionmaker 实例，调用即得 Session
    app.state.db_session_factory = sessionmaker_

    # 2) 僵尸任务恢复
    recovered = _recover_zombie_jobs(sessionmaker_)
    if recovered:
        logger.warning("恢复 %d 个中断任务 → failed", recovered)

    # 3) 图 / 向量内存态（SQLite 为唯一持久真相，启动全量加载）
    from app.storage.graph_store import GraphStore
    from app.storage.vector_store import VectorStore

    graph_store = GraphStore()
    graph_store.load(sessionmaker_)
    app.state.graph_store = graph_store
    vector_store = VectorStore(dim=settings.llm_embedding_dim, embedding_model=settings.llm_embedding_model)
    vector_store.load(sessionmaker_)
    app.state.vector_store = vector_store

    # 服务层通过 runtime 读取（不依赖 request 传递）
    from app.storage import runtime

    runtime.set_stores(graph_store, vector_store)
    logger.info(
        "内存态就绪：图 %d 节点 / %d 边，向量 %d 条",
        graph_store.node_count, graph_store.edge_count, vector_store.count,
    )

    # 4) AUTO_SEED
    if settings.auto_seed and Path(settings.seed_docs_path).is_dir():
        try:
            await seed_docs_if_needed(settings)
        except Exception:
            logger.exception("AUTO_SEED 失败（不影响启动）")

    yield

    logger.info("应用关闭")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(
        title="GraphRAG 客服系统",
        version=__version__,
        lifespan=lifespan,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
    )
    app.state.settings = settings

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    from app.api import admin, chat, documents, feedback, graph, health, jobs, stats

    for r in (
        health.router, chat.router, documents.router, jobs.router,
        graph.router, feedback.router, stats.router, admin.router,
    ):
        app.include_router(r, prefix="/api")

    return app


app = create_app()
