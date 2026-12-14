"""健康检查。"""

from fastapi import APIRouter, Request, Response
from sqlalchemy import text

from app import __version__

router = APIRouter(tags=["health"])


@router.get("/health")
async def health(request: Request, response: Response) -> dict:
    payload: dict = {
        "status": "ok",
        "version": __version__,
        "llm_mock": request.app.state.settings.llm_mock,
    }

    # 数据库连通性 + 基础计数
    try:
        db = request.app.state.db_session_factory()
        try:
            counts: dict[str, int] = {}
            for table, label in (
                ("documents", "documents"),
                ("chunks", "chunks"),
                ("entities", "entities"),
                ("relations", "relations"),
                ("feedback", "feedback"),
            ):
                counts[label] = db.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar() or 0
            payload["db"] = counts
        finally:
            db.close()
    except Exception:  # pragma: no cover
        payload["status"] = "degraded"
        response.status_code = 503

    # 图/向量内存态（P3 起存在）
    graph_store = getattr(request.app.state, "graph_store", None)
    if graph_store is not None:
        payload["graph_nodes"] = graph_store.node_count
        payload["graph_edges"] = graph_store.edge_count
    vector_store = getattr(request.app.state, "vector_store", None)
    if vector_store is not None:
        payload["vectors"] = vector_store.count
    return payload
