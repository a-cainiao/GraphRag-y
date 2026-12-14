"""用户反馈 API。"""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_db, visitor
from app.db.models import Message, Conversation
from app.services import feedback as fb_service

router = APIRouter(prefix="/feedback", tags=["feedback"])


class FeedbackRequest(BaseModel):
    message_id: int
    rating: int = Field(description="1=点赞，-1=点踩")
    reason: str | None = Field(default=None, description="no_answer|wrong|outdated|irrelevant|incomplete|other")
    comment: str | None = Field(default=None, max_length=2000)


@router.post("")
async def submit_feedback(req: FeedbackRequest, owner: str = Depends(visitor), db: Session = Depends(get_db)) -> dict:
    if not db.query(Message.id).join(Conversation).filter(
        Message.id == req.message_id, Conversation.owner_hash == owner
    ).first():
        raise HTTPException(404, "消息不存在")
    try:
        fb, changes = fb_service.submit_feedback(
            db,
            message_id=req.message_id,
            rating=req.rating,
            reason=req.reason,
            comment=req.comment,
        )
    except fb_service.FeedbackError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {
        "id": fb.id,
        "status": fb.status,
        "chunk_weights_updated": changes,
    }
