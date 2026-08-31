"""图谱查询 API：子图 / 实体列表 / 实体详情。"""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.core.text import normalize_name
from app.db.models import Chunk, Document, Entity, EntityChunk
from app.storage import runtime

router = APIRouter(prefix="/graph", tags=["graph"])


def _entity_brief(e: Entity) -> dict:
    return {
        "id": e.id,
        "name": e.name,
        "entity_type": e.entity_type,
        "description": e.description,
        "aliases": e.aliases or [],
        "mention_count": e.mention_count,
        "weight": e.weight,
    }


@router.get("")
async def get_graph(
    q: str | None = Query(default=None, description="按名称/别名检索种子实体"),
    entity_ids: str | None = Query(default=None, description="逗号分隔的实体 id"),
    entity_type: str | None = Query(default=None),
    depth: int = Query(default=1, ge=0, le=2),
    limit: int = Query(default=80, ge=1, le=300),
) -> dict:
    """以种子实体为中心的邻域子图（无种子时取高提及实体）。"""
    graph_store = runtime.get_graph()

    seeds: list[int] = []
    if entity_ids:
        seeds = [int(x) for x in entity_ids.split(",") if x.strip().isdigit()]
    elif q:
        norm = normalize_name(q)
        for nid, attrs in graph_store.graph.nodes(data=True):
            if entity_type and attrs.get("entity_type") != entity_type:
                continue
            names = [normalize_name(attrs.get("name", ""))] + [
                normalize_name(a) for a in attrs.get("aliases", [])
            ]
            if any(norm == n or (len(norm) >= 2 and norm in n) for n in names if n):
                seeds.append(nid)
        seeds = seeds[:20]

    if not seeds:
        # 默认视图：按提及数取头部实体
        ranked = sorted(
            graph_store.graph.nodes(data=True),
            key=lambda item: item[1].get("mention_count", 0),
            reverse=True,
        )
        for nid, attrs in ranked[:12]:
            if not entity_type or attrs.get("entity_type") == entity_type:
                seeds.append(nid)

    result = graph_store.subgraph(seeds, hops=depth, neighbor_limit=15, max_nodes=limit)
    return {
        "nodes": result["nodes"],
        "edges": result["edges"],
        "seed_ids": seeds,
        "total_nodes": graph_store.node_count,
        "total_edges": graph_store.edge_count,
    }


@router.get("/entities")
async def list_entities(
    db: Session = Depends(get_db),
    search: str | None = Query(default=None),
    entity_type: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
) -> dict:
    q = db.query(Entity)
    if search:
        q = q.filter(Entity.name.like(f"%{search}%"))
    if entity_type:
        q = q.filter(Entity.entity_type == entity_type)
    total = q.count()
    items = (
        q.order_by(Entity.mention_count.desc(), Entity.id)
        .offset((page - 1) * size)
        .limit(size)
        .all()
    )
    return {"total": total, "page": page, "size": size, "items": [_entity_brief(e) for e in items]}


@router.get("/entities/{entity_id}")
async def get_entity(entity_id: int, db: Session = Depends(get_db)) -> dict:
    e = db.get(Entity, entity_id)
    if e is None:
        raise HTTPException(404, "实体不存在")

    graph_store = runtime.get_graph()
    neighbors = graph_store.neighbors(entity_id, limit=50)
    for row in neighbors:
        other = graph_store.node_info(row["other_id"])
        row["other_name"] = other["name"] if other else "?"
        row["other_type"] = other.get("entity_type") if other else None

    links = (
        db.query(EntityChunk, Chunk, Document)
        .join(Chunk, EntityChunk.chunk_id == Chunk.id)
        .join(Document, Chunk.document_id == Document.id)
        .filter(EntityChunk.entity_id == entity_id)
        .order_by(EntityChunk.mention_count.desc())
        .limit(30)
        .all()
    )
    return {
        **_entity_brief(e),
        "neighbors": neighbors,
        "chunks": [
            {
                "chunk_id": chunk.id,
                "mention_count": link.mention_count,
                "chunk_type": chunk.chunk_type,
                "heading_path": chunk.heading_path,
                "content": chunk.content[:300],
                "document_id": document.id,
                "document_title": document.title,
            }
            for link, chunk, document in links
        ],
    }
