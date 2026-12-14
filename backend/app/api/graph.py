"""图谱查询 API：子图 / 实体列表 / 实体详情。"""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.core.text import normalize_name
from app.db.models import Chunk, Document, Entity, EntityChunk, RelationEvidence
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
    entity_ids: str | None = Query(default=None, max_length=4096, description="逗号分隔的实体 id"),
    entity_type: str | None = Query(default=None),
    depth: int = Query(default=1, ge=0, le=2),
    limit: int = Query(default=80, ge=1, le=300),
) -> dict:
    """以种子实体为中心的邻域子图（无种子时取高提及实体）。"""
    graph_store = runtime.get_graph()

    seeds: list[int] = []
    if entity_ids:
        for token in entity_ids.split(","):
            if token.strip().isdecimal():
                nid = int(token.strip())
                info = graph_store.node_info(nid)
                if info and (not entity_type or info["entity_type"] == entity_type):
                    seeds.append(nid)
    elif q and q.strip():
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

    else:
        # 默认视图：按提及数取头部实体
        ranked = sorted(
            graph_store.graph.nodes(data=True),
            key=lambda item: item[1].get("mention_count", 0),
            reverse=True,
        )
        for nid, attrs in ranked:
            if not entity_type or attrs.get("entity_type") == entity_type:
                seeds.append(nid)
                if len(seeds) == limit:
                    break

    seeds = list(dict.fromkeys(seeds))[:limit]
    result = graph_store.subgraph(seeds, hops=depth, neighbor_limit=15, max_nodes=limit)
    return {
        "nodes": result["nodes"],
        "edges": result["edges"],
        "seed_ids": seeds if (entity_ids or q) else [],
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
        norm = normalize_name(search)
        ids = [
            nid for nid, attrs in runtime.get_graph().graph.nodes(data=True)
            if any(norm in normalize_name(name) for name in [attrs["name"], *attrs["aliases"]])
        ]
        q = q.filter(Entity.id.in_(ids))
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
    # 每条边只取前五份证据。按边分组截断，避免逐边查询和全量加载正文。
    ranked = select(
        RelationEvidence.relation_id, RelationEvidence.chunk_id,
        func.row_number().over(
            partition_by=RelationEvidence.relation_id, order_by=RelationEvidence.chunk_id
        ).label("position"),
    ).where(RelationEvidence.relation_id.in_([n["relation_id"] for n in neighbors])).subquery()
    evidence = {}
    for rid, cid, did, title, heading, snippet in db.execute(
        select(ranked.c.relation_id, Chunk.id, Document.id, Document.title, Chunk.heading_path,
               func.substr(Chunk.content, 1, 300))
        .join(Chunk, ranked.c.chunk_id == Chunk.id)
        .join(Document, Chunk.document_id == Document.id)
        .where(ranked.c.position <= 5)
        .order_by(ranked.c.relation_id, ranked.c.position)
    ):
        evidence.setdefault(rid, []).append({
            "chunk_id": cid, "document_id": did, "document_title": title,
            "heading_path": heading, "content": snippet,
        })
    for row in neighbors:
        row["evidence"] = evidence.get(row["relation_id"], [])
        other = graph_store.node_info(row["other_id"])
        row["other_name"] = other["name"] if other else "?"
        row["other_type"] = other.get("entity_type") if other else None

    links = (
        db.query(EntityChunk.mention_count, Chunk.id.label("chunk_id"), Chunk.chunk_type,
                 Chunk.heading_path, func.substr(Chunk.content, 1, 300).label("content"),
                 Document.id.label("document_id"), Document.title.label("document_title"))
        .select_from(EntityChunk)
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
        "chunks": [row._asdict() for row in links],
    }
