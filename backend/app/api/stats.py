"""统计与缺口 API。"""

from collections import Counter
from datetime import datetime, timedelta, timezone
import re

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.db.models import Chunk, Conversation, Document, Entity, Feedback, IngestionJob, Message, Relation
from app.services.feedback import list_gaps

router = APIRouter(prefix="/stats", tags=["stats"])


@router.get("/overview")
def overview(db: Session = Depends(get_db)) -> dict:
    votes = dict(db.query(Feedback.rating, func.count()).filter(
        Feedback.status != "dismissed").group_by(Feedback.rating).all())
    counts = dict(db.query(IngestionJob.status, func.count()).group_by(IngestionJob.status).all())
    answers = db.query(Message.id).filter_by(role="assistant", status="complete")
    total = answers.count()
    hits = answers.filter_by(low_confidence=False).count()
    today = datetime.now(timezone.utc).date()
    days = [(today - timedelta(days=i)).isoformat() for i in reversed(range(7))]
    daily = {(day, role): count for day, role, count in db.query(
        func.date(Message.created_at), Message.role, func.count()
    ).filter(Message.status == "complete", Message.created_at >= days[0])
        .group_by(func.date(Message.created_at), Message.role)}
    top_entities = (
        db.query(Entity).order_by(Entity.mention_count.desc(), Entity.id).limit(10).all()
    )

    # 高频被引用 chunk（从 assistant 消息的检索上下文聚合）
    cited: Counter = Counter()
    for ctx, content in db.query(Message.retrieval_context, Message.content).filter_by(
        role="assistant", status="complete", low_confidence=False
    ).yield_per(100):
        used = {int(n) for n in re.findall(r"\[(\d{1,4})\]", content)}
        for c in (ctx or {}).get("chunks") or []:
            if isinstance(c, dict) and "chunk_id" in c and c.get("no") in used:
                cited[c["chunk_id"]] += 1
    top_cited_ids = [cid for cid, _ in cited.most_common(10)]
    top_cited = []
    if top_cited_ids:
        for chunk, title in db.query(Chunk, Document.title).join(Document).filter(Chunk.id.in_(top_cited_ids)):
            top_cited.append({
                "chunk_id": chunk.id,
                "heading_path": chunk.heading_path,
                "document_title": title,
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
        "hit_rate": hits / total if total else None,
        "satisfaction": votes.get(1, 0) / sum(votes.values()) if votes else None,
        "failed_jobs": counts.get("failed", 0),
        "pending_jobs": counts.get("pending", 0) + counts.get("running", 0),
        "trend": [{"date": day, "questions": daily.get((day, "user"), 0),
                   "answered": daily.get((day, "assistant"), 0)} for day in days],
        "feedback": {
            "up": votes.get(1, 0),
            "down": votes.get(-1, 0),
            "pending": db.query(Feedback.id).filter_by(status="pending").count(),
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
