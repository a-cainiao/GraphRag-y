"""Visitor-owned conversation endpoints."""
from contextlib import aclosing
import json

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session
from sse_starlette.sse import EventSourceResponse

from app.api.deps import get_db, owned_conversation, visitor
from app.db.base import session_factory
from app.db.models import Conversation
from app.services.chat import conversation_to_dict, stream_chat
from app.services.feedback import remove_conversation_feedback

router = APIRouter(tags=["chat"])


class ChatRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    conversation_id: int | None = None
    message: str = Field(min_length=1, max_length=4000)


class Rename(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=64)


@router.post("/chat/stream")
async def chat_stream(req: ChatRequest, response: Response, owner: str = Depends(visitor)):
    sm = session_factory()
    if req.conversation_id is not None:
        with sm() as db:
            owned_conversation(db, req.conversation_id, owner)

    async def events():
        async with aclosing(stream_chat(sm, conversation_id=req.conversation_id, message=req.message,
                                        owner=owner)) as stream:
            async for event in stream:
                yield {"event": event["event"], "data": json.dumps(event["data"], ensure_ascii=False)}

    stream = EventSourceResponse(events(), ping=15, send_timeout=60)
    # A direct first POST must receive the visitor cookie even without a prior GET.
    if "set-cookie" in response.headers:
        stream.headers.append("set-cookie", response.headers["set-cookie"])
    return stream


@router.get("/conversations")
def list_conversations(q: str = Query("", max_length=100), offset: int = Query(0, ge=0),
                       limit: int = Query(100, ge=1, le=100), owner: str = Depends(visitor),
                       db: Session = Depends(get_db)) -> list[dict]:
    query = db.query(Conversation).filter_by(owner_hash=owner)
    if q.strip():
        query = query.filter(Conversation.title.contains(q.strip(), autoescape=True))
    return [conversation_to_dict(c) for c in query.order_by(Conversation.id.desc()).offset(offset).limit(limit)]


@router.get("/conversations/{conversation_id}")
def get_conversation(conversation_id: int, owner: str = Depends(visitor), db: Session = Depends(get_db)) -> dict:
    return conversation_to_dict(owned_conversation(db, conversation_id, owner), with_messages=True)


@router.patch("/conversations/{conversation_id}")
async def rename(conversation_id: int, req: Rename, owner: str = Depends(visitor), db: Session = Depends(get_db)) -> dict:
    conv = owned_conversation(db, conversation_id, owner)
    conv.title = req.title
    db.commit()
    return conversation_to_dict(conv)


@router.delete("/conversations/{conversation_id}")
async def delete_conversation(conversation_id: int, owner: str = Depends(visitor), db: Session = Depends(get_db)) -> dict:
    conv = owned_conversation(db, conversation_id, owner)
    remove_conversation_feedback(db, conv.id)
    db.delete(conv)
    db.commit()
    return {"deleted": conversation_id}
