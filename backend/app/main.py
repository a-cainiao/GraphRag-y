"""FastAPI entry point for one worker with a SQLite-backed local index."""
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import update

from app import __version__
from app.api import admin, auth, chat, documents, feedback, graph, health, jobs, operations, stats
from app.api.deps import require_admin
from app.core.config import Settings, get_settings
from app.core.logging import get_logger, setup_logging
from app.core.requests import RequestLog
from app.db import base as db_base
from app.db.migrate import migrate
from app.db.models import Message
from app.services import ingestion, lexical
from app.storage import runtime
from app.storage.graph_store import GraphStore
from app.storage.vector_store import VectorStore

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = app.state.settings
    setup_logging(settings.app_debug)
    settings.uploads_path.mkdir(parents=True, exist_ok=True)
    engine = db_base.init_db_engine(settings.resolved_database_url)
    try:
        migrate(engine)
        sm = app.state.db_session_factory = db_base.session_factory()
        with sm.begin() as db:
            operations.load_options(db, settings)
            db.execute(update(Message).where(Message.status == "streaming").values(status="cancelled"))
        graph_store = app.state.graph_store = GraphStore()
        vector_store = app.state.vector_store = VectorStore(
            dim=settings.llm_embedding_dim, embedding_model=settings.llm_embedding_model)
        graph_store.load(sm)
        vector_store.load(sm)
        runtime.set_stores(graph_store, vector_store)
        lexical.invalidate()
        logger.info("已恢复 %s 个文档任务", ingestion.recover_jobs())
        if settings.auto_seed and settings.seed_docs_path.is_dir():
            try:
                await ingestion.scan_seed_docs(wait=False)
            except Exception:
                logger.exception("自动扫描文档失败，请检查知识目录")
        yield
    finally:
        await ingestion.shutdown_jobs()
        app.state.sessions.clear()
        engine.dispose()


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(title="Ame GraphRAG 客服系统", version=__version__, lifespan=lifespan,
                  docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None)
    app.state.settings = settings
    app.state.sessions = {}
    app.state.login_failures = {}
    origins = settings.cors_origin_list
    app.add_middleware(RequestLog, origins=origins)
    if origins:
        app.add_middleware(CORSMiddleware, allow_origins=origins, allow_credentials=True,
                           allow_methods=["*"], allow_headers=["*"])
    for module in (health, auth, chat, feedback):
        app.include_router(module.router, prefix="/api")
    for module in (admin, documents, jobs, graph, stats, operations):
        app.include_router(module.router, prefix="/api", dependencies=[Depends(require_admin)])
    return app


app = create_app()
