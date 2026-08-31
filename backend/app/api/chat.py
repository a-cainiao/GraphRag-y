"""对话 API：SSE 流式 + 会话管理。"""

import json

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.db.base import session_factory
from app.db.models import Conversation
from app.services.chat import conversation_to_dict, stream_chat

router = APIRouter(tags=["chat"])


class ChatRequest(BaseModel):
    conversation_id: int | None = None
    message: str = Field(min_length=1, max_length=4000)


@router.post("/chat/stream")
async def chat_stream(req: ChatRequest) -> StreamingResponse:
    sm = session_factory()

    async def event_stream():
        def frame(event: str, data) -> str:
            payload = json.dumps(data, ensure_ascii=False)
            return f"event: {event}\ndata: {payload}\n\n"

        try:
            async for event in stream_chat(sm, conversation_id=req.conversation_id, message=req.message):
                yield frame(event["event"], event["data"])
        except Exception as exc:  # 兜底：保证连接以 error 事件结束
            yield frame("error", {"message": str(exc)})

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",  # nginx 不缓冲
        },
    )


@router.get("/conversations")
async def list_conversations(db: Session = Depends(get_db)) -> list[dict]:
    convs = db.query(Conversation).order_by(Conversation.id.desc()).limit(100).all()
    return [conversation_to_dict(c) for c in convs]


@router.get("/conversations/{conversation_id}")
async def get_conversation(conversation_id: int, db: Session = Depends(get_db)) -> dict:
    conv = db.get(Conversation, conversation_id)
    if conv is None:
        raise HTTPException(404, "会话不存在")
    return conversation_to_dict(conv, with_messages=True)


@router.delete("/conversations/{conversation_id}")
async def delete_conversation(conversation_id: int, db: Session = Depends(get_db)) -> dict:
    conv = db.get(Conversation, conversation_id)
    if conv is None:
        raise HTTPException(404, "会话不存在")
    db.delete(conv)
    db.commit()
    return {"deleted": conversation_id}
