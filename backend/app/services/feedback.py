"""反馈优化：权重升降、审查动作、知识缺口分析。

权重算法（可解释、可从计数全量重算）：
    weight = clamp(neg_factor^neg × pos_factor^pos, w_min, w_max)
- 提交反馈：命中 chunk 计数 ±1 并重算权重
- dismissed（误操作）：回滚计数
- recompute：全量重建（幂等）
"""

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import Chunk, Feedback, Message


class FeedbackError(Exception):
    """业务校验失败。"""


def compute_weight(pos_count: int, neg_count: int) -> float:
    s = get_settings()
    w = (s.feedback_neg_factor ** max(neg_count, 0)) * (s.feedback_pos_factor ** max(pos_count, 0))
    return round(min(max(w, s.chunk_weight_min), s.chunk_weight_max), 4)


def _hit_chunk_ids(db: Session, message: Message) -> list[int]:
    ctx = message.retrieval_context or {}
    if message.low_confidence:
        return []
    hits = {c["chunk_id"]: c for c in ctx.get("chunks", []) if "content" in c}
    live = {cid for cid, did, text in db.query(Chunk.id, Chunk.document_id, Chunk.content)
            .filter(Chunk.id.in_(hits)) if (hits[cid].get("document_id"), hits[cid]["content"]) == (did, text)}
    return [cid for cid in hits if cid in live]


def remove_conversation_feedback(db: Session, conversation_id: int) -> None:
    for fb in db.query(Feedback).filter(Feedback.conversation_id == conversation_id, Feedback.status != "dismissed"):
        _apply_counts(db, fb.chunk_ids or [], fb.rating, sign=-1)


def _apply_counts(db: Session, chunk_ids: list[int], rating: int, sign: int = 1) -> None:
    for chunk in db.query(Chunk).filter(Chunk.id.in_(chunk_ids)).all():
        if rating > 0:
            chunk.pos_count = max(0, chunk.pos_count + sign)
        else:
            chunk.neg_count = max(0, chunk.neg_count + sign)
        chunk.weight = compute_weight(chunk.pos_count, chunk.neg_count)
        db.add(chunk)


def submit_feedback(
    db: Session,
    *,
    message_id: int,
    rating: int,
    reason: str | None = None,
    comment: str | None = None,
) -> tuple[Feedback, list[dict]]:
    """提交 👍/👎。同一消息重复提交 = 替换（先回滚旧计数）。返回 (feedback, 权重变化明细)。"""
    if rating not in (1, -1):
        raise FeedbackError("rating 只能是 1 或 -1")
    message = db.get(Message, message_id)
    if message is None:
        raise FeedbackError("消息不存在")
    if message.role != "assistant":
        raise FeedbackError("只能对客服回答进行反馈")

    if message.status != "complete":
        raise FeedbackError("回答还未完成")
    chunk_ids = _hit_chunk_ids(db, message)
    before = {c.id: c.weight for c in db.query(Chunk).filter(Chunk.id.in_(chunk_ids)).all()} if chunk_ids else {}

    old = db.query(Feedback).filter_by(message_id=message_id).one_or_none()
    if old is not None:
        if old.status != "dismissed":
            _apply_counts(db, old.chunk_ids or [], old.rating, sign=-1)
        db.delete(old)
        db.flush()

    fb = Feedback(
        message_id=message_id,
        conversation_id=message.conversation_id,
        rating=rating,
        reason=reason,
        comment=comment,
        status="pending",
        chunk_ids=chunk_ids,
    )
    db.add(fb)
    _apply_counts(db, chunk_ids, rating, sign=1)
    db.flush()

    changes = [
        {"chunk_id": cid, "old": before.get(cid), "new": None}
        for cid in chunk_ids
    ]
    after = {c.id: c.weight for c in db.query(Chunk).filter(Chunk.id.in_(chunk_ids)).all()}
    for item in changes:
        item["new"] = after.get(item["chunk_id"])
    db.commit()
    return fb, changes


def review_feedback(db: Session, feedback_id: int, action: str, admin_note: str | None = None) -> Feedback:
    """审查：resolved（确认问题，保留计数）/ dismissed（误操作，回滚计数）。"""
    if action not in ("resolved", "dismissed"):
        raise FeedbackError("action 只能是 resolved 或 dismissed")
    fb = db.get(Feedback, feedback_id)
    if fb is None:
        raise FeedbackError("反馈不存在")
    if fb.status != "pending":
        raise FeedbackError(f"反馈已处理（{fb.status}）")

    if action == "dismissed":
        _apply_counts(db, fb.chunk_ids or [], fb.rating, sign=-1)
    fb.status = action
    fb.admin_note = admin_note
    fb.reviewed_at = datetime.now(timezone.utc)
    db.add(fb)
    db.commit()
    return fb


def recompute_all(db: Session) -> dict:
    """从 pos/neg 计数全量重建权重（幂等；手工 override 会被覆盖）。"""
    changed = 0
    for chunk in db.query(Chunk).all():
        new_w = compute_weight(chunk.pos_count, chunk.neg_count)
        if abs(new_w - chunk.weight) > 1e-9:
            changed += 1
        chunk.weight = new_w
        db.add(chunk)
    db.commit()
    return {"total": db.query(Chunk).count(), "changed": changed}


def set_chunk_weight(db: Session, chunk_id: int, weight: float) -> Chunk:
    """管理台手工调权（override）。"""
    s = get_settings()
    if not (s.chunk_weight_min <= weight <= s.chunk_weight_max):
        raise FeedbackError(f"权重需在 [{s.chunk_weight_min}, {s.chunk_weight_max}] 区间")
    chunk = db.get(Chunk, chunk_id)
    if chunk is None:
        raise FeedbackError("chunk 不存在")
    chunk.weight = weight
    db.add(chunk)
    db.commit()
    return chunk


def list_gaps(db: Session, limit: int = 50) -> list[dict]:
    """知识缺口 = 低置信消息 ∪ 差评消息；no_answer 优先，按时间倒序。"""
    gaps: list[dict] = []

    low_conf_msgs = (
        db.query(Message, Feedback)
        .outerjoin(Feedback, Feedback.message_id == Message.id)
        .filter(Message.role == "assistant", Message.low_confidence.is_(True))
        .order_by(Message.id.desc())
        .limit(limit)
        .all()
    )
    for msg, fb in low_conf_msgs:
        # 找该会话中的上一条用户消息作为问题
        user_msg = (
            db.query(Message)
            .filter(Message.conversation_id == msg.conversation_id, Message.id < msg.id, Message.role == "user")
            .order_by(Message.id.desc())
            .first()
        )
        gaps.append({
            "type": "low_confidence",
            "message_id": msg.id,
            "conversation_id": msg.conversation_id,
            "question": user_msg.content if user_msg else "",
            "answer": msg.content[:200],
            "reason": fb.reason if fb else None,
            "rating": fb.rating if fb else None,
            "created_at": msg.created_at.isoformat(),
        })

    neg_fbs = (
        db.query(Feedback, Message)
        .join(Message, Feedback.message_id == Message.id)
        .filter(Feedback.rating == -1)
        .order_by(Feedback.id.desc())
        .limit(limit)
        .all()
    )
    for fb, msg in neg_fbs:
        user_msg = (
            db.query(Message)
            .filter(Message.conversation_id == msg.conversation_id, Message.id < msg.id, Message.role == "user")
            .order_by(Message.id.desc())
            .first()
        )
        gaps.append({
            "type": "negative",
            "message_id": msg.id,
            "feedback_id": fb.id,
            "conversation_id": msg.conversation_id,
            "question": user_msg.content if user_msg else "",
            "answer": msg.content[:200],
            "reason": fb.reason,
            "rating": fb.rating,
            "comment": fb.comment,
            "created_at": fb.created_at.isoformat(),
        })

    # 去重（同 message 只留一条，负反馈优先）并排序：no_answer 优先
    seen: set[int] = set()
    deduped: list[dict] = []
    for g in sorted(gaps, key=lambda x: (0 if x.get("reason") == "no_answer" else 1,)):
        if g["message_id"] in seen:
            continue
        seen.add(g["message_id"])
        deduped.append(g)
    return deduped[:limit]


def feedback_to_dict(fb: Feedback, *, with_message: bool = True, db: Session | None = None) -> dict:
    data = {
        "id": fb.id,
        "message_id": fb.message_id,
        "conversation_id": fb.conversation_id,
        "rating": fb.rating,
        "reason": fb.reason,
        "comment": fb.comment,
        "status": fb.status,
        "admin_note": fb.admin_note,
        "chunk_ids": fb.chunk_ids or [],
        "created_at": fb.created_at.isoformat(),
        "reviewed_at": fb.reviewed_at.isoformat() if fb.reviewed_at else None,
    }
    if with_message and db is not None:
        msg = db.get(Message, fb.message_id)
        user_msg = None
        if msg is not None:
            user_msg = (
                db.query(Message)
                .filter(
                    Message.conversation_id == msg.conversation_id,
                    Message.id < msg.id,
                    Message.role == "user",
                )
                .order_by(Message.id.desc())
                .first()
            )
        data["question"] = user_msg.content if user_msg else ""
        data["answer"] = msg.content[:300] if msg else ""
        if msg is not None and db is not None:
            ctx = msg.retrieval_context or {}
            data["hit_chunks"] = [
                {"chunk_id": c.get("chunk_id"), "rrf": c.get("rrf"), "cosine": c.get("cosine")}
                for c in (ctx.get("chunks") or [])
            ][:8]
    return data
