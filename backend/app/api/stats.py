"""统计与缺口 API。"""

from collections import Counter

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.db.models import Chunk, Conversation, Document, Entity, Feedback, Message, Relation
from app.services.feedback import list_gaps

router = APIRouter(prefix="/stats", tags=["stats"])


@router.get("/overview")
async def overview(db: Session = Depends(get_db)) -> dict:
    fb_rows = db.query(Feedback).all()
    top_entities = (
        db.query(Entity).order_by(Entity.mention_count.desc(), Entity.id).limit(10).all()
    )

    # 高频被引用 chunk（从 assistant 消息的检索上下文聚合）
    cited: Counter = Counter()
    for (ctx,) in db.query(Message.retrieval_context).filter(
        Message.role == "assistant", Message.retrieval_context.is_not(None)
    ).all():
        for c in (ctx or {}).get("chunks") or []:
            if isinstance(c, dict) and "chunk_id" in c:
                cited[c["chunk_id"]] += 1
    top_cited_ids = [cid for cid, _ in cited.most_common(10)]
    top_cited = []
    if top_cited_ids:
        for chunk in db.query(Chunk).filter(Chunk.id.in_(top_cited_ids)).all():
            doc = db.get(Document, chunk.document_id)
            top_cited.append({
                "chunk_id": chunk.id,
                "heading_path": chunk.heading_path,
                "document_title": doc.title if doc else "",
                "weight": chunk.weight,
                "pos_count": chunk.pos_count,
                "neg_count": chunk.neg_count,
                "cited_count": cited[chunk.id],
            })
        top_cited.sort(key=lambda x: x["cited_count"], reverse=True)

    return {
        "documents": db.query(Document).count(),
        "chunks": db.query(Chunk).count(),
        "entities": db.query(Entity).count(),
        "relations": db.query(Relation).count(),
        "conversations": db.query(Conversation).count(),
        "messages": db.query(Message).count(),
        "feedback": {
            "up": sum(1 for f in fb_rows if f.rating == 1),
            "down": sum(1 for f in fb_rows if f.rating == -1),
            "pending": sum(1 for f in fb_rows if f.status == "pending"),
        },
        "top_entities": [
            {"id": e.id, "name": e.name, "entity_type": e.entity_type, "mention_count": e.mention_count}
            for e in top_entities
        ],
        "top_cited_chunks": top_cited,
    }


@router.get("/gaps")
async def gaps(db: Session = Depends(get_db), limit: int = Query(default=50, ge=1, le=200)) -> dict:
    return {"items": list_gaps(db, limit=limit)}
