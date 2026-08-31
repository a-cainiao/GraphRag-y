"""管理 API：审查反馈、调权、补录知识、实体合并。

除 /admin/login 外全部经 require_admin 校验（ADMIN_PASSWORD 为空放行=开发模式）。
"""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_admin
from app.core.config import get_settings
from app.db.base import session_factory
from app.db.models import Feedback
from app.services import feedback as fb_service
from app.services import ingestion, merger
from app.services.feedback import feedback_to_dict
from app.storage import runtime

router = APIRouter(prefix="/admin", tags=["admin"])


# ---------- 登录 ----------
class LoginRequest(BaseModel):
    password: str


@router.post("/login")
async def login(req: LoginRequest) -> dict:
    expected = get_settings().admin_password
    if not expected:
        return {"ok": True, "dev_mode": True}
    if req.password != expected:
        raise HTTPException(401, "密码错误")
    return {"ok": True}


# ---------- 反馈审查 ----------
admin_router = APIRouter(dependencies=[Depends(require_admin)])


@admin_router.get("/feedback")
async def list_feedback(
    db: Session = Depends(get_db),
    status: str | None = None,
    rating: int | None = None,
    page: int = 1,
    size: int = 20,
) -> dict:
    q = db.query(Feedback)
    if status:
        q = q.filter(Feedback.status == status)
    if rating is not None:
        q = q.filter(Feedback.rating == rating)
    total = q.count()
    items = (
        q.order_by(Feedback.id.desc())
        .offset((page - 1) * size)
        .limit(size)
        .all()
    )
    return {
        "total": total,
        "page": page,
        "size": size,
        "items": [feedback_to_dict(f, db=db) for f in items],
    }


class ReviewRequest(BaseModel):
    action: str = Field(description="resolved | dismissed")
    admin_note: str | None = None


@admin_router.patch("/feedback/{feedback_id}")
async def review_feedback(feedback_id: int, req: ReviewRequest, db: Session = Depends(get_db)) -> dict:
    try:
        fb = fb_service.review_feedback(db, feedback_id, req.action, req.admin_note)
    except fb_service.FeedbackError as exc:
        raise HTTPException(400, str(exc)) from exc
    return feedback_to_dict(fb, db=db)


@admin_router.post("/feedback/recompute")
async def recompute(db: Session = Depends(get_db)) -> dict:
    return fb_service.recompute_all(db)


# ---------- 手工调权 ----------
class WeightRequest(BaseModel):
    weight: float


@admin_router.post("/chunks/{chunk_id}/weight")
async def set_weight(chunk_id: int, req: WeightRequest, db: Session = Depends(get_db)) -> dict:
    try:
        chunk = fb_service.set_chunk_weight(db, chunk_id, req.weight)
    except fb_service.FeedbackError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"chunk_id": chunk.id, "weight": chunk.weight}


# ---------- 补录知识（反馈闭环载体） ----------
class ManualDocRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    answer: str = Field(min_length=1, max_length=4000)
    heading: str | None = Field(default=None, max_length=100)


@admin_router.post("/documents", status_code=201)
async def add_manual_document(req: ManualDocRequest, db: Session = Depends(get_db)) -> dict:
    """把补录的 Q&A 拼成标准 markdown 文档 → 走同一摄取管线。"""
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    heading = req.heading or "补录答疑"
    content = (
        f"# 人工补录 · {today}\n\n"
        f"## {heading}\n\n"
        f"Q：{req.question.strip()}\n"
        f"A：{req.answer.strip()}\n"
    )
    filename = f"manual_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}.md"
    try:
        doc, job = ingestion.create_document_with_job(
            db, filename=filename, content=content, source_type="manual"
        )
    except ingestion.DuplicateDocumentError as exc:
        raise HTTPException(409, str(exc)) from exc
    ingestion.start_job(job.id)
    return {"id": doc.id, "job_id": job.id, "title": doc.title}


# ---------- 实体手工合并 ----------
class MergeRequest(BaseModel):
    source_id: int
    target_id: int


@admin_router.post("/graph/merge")
async def merge_entities(req: MergeRequest, db: Session = Depends(get_db)) -> dict:
    try:
        result = merger.merge_entities_manually(db, req.source_id, req.target_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    runtime.get_graph().rebuild(session_factory())
    return result


router.include_router(admin_router)
