"""对话服务：检索 → SSE 流式生成 → 引用后处理 → 落库。

SSE 事件序列：
  meta {conversation_id, message_id, rewritten_query, matched_entities, low_confidence}
  delta {content} × N
  references {items: [...]}
  done {finish_reason, latency_ms, low_confidence}
  error {message}（异常时替代上述后续事件）
"""

import re
import time
from collections.abc import AsyncIterator

from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.core.logging import get_logger
from app.db.models import Conversation, Message
from app.llm.client import get_llm
from app.services.retrieval import RetrievalResult, build_answer_messages, retrieve

logger = get_logger(__name__)

LOW_CONFIDENCE_ANSWER = (
    "抱歉，知识库中暂时没有这方面的信息。\n\n"
    "您可以先问问 Ame 分身相关功能（如漫游社交、兴趣岛、华董汇资源对接等），"
    "或点击下方反馈告诉我们您想了解的内容，我们会尽快补充知识库。"
)

CITATION_RE = re.compile(r"\[(\d{1,6})\]")


def sanitize_citations(answer: str, result: RetrievalResult) -> str:
    """只保留指向真实引用的 [n] 标记；无任何合法标记时文末附参考来源。"""
    valid = {c.no for c in result.chunks}

    def _keep(m: re.Match) -> str:
        return m.group(0) if int(m.group(1)) in valid else ""

    cleaned = CITATION_RE.sub(_keep, answer)
    if not valid or any(int(n) in valid for n in CITATION_RE.findall(answer)):
        return cleaned
    refs = " ".join(f"[{c.no}]" for c in result.chunks[:3])
    return f"{cleaned.rstrip()}\n\n参考来源 {refs}"


async def stream_chat(sm: sessionmaker, *, conversation_id: int | None, message: str,
                      owner: str) -> AsyncIterator[dict]:
    """Never keep an open DB transaction while waiting for model output."""
    started = time.perf_counter()
    parts: list[str] = []
    result = None
    status = "cancelled"
    error = None
    assistant_id = None
    content = ""
    with sm.begin() as db:
        if conversation_id is None:
            conv = Conversation(owner_hash=owner, title=message[:24])
            db.add(conv)
            db.flush()
            conversation_id = conv.id
        elif not db.query(Conversation.id).filter_by(id=conversation_id, owner_hash=owner).first():
            error = "会话不存在"
        if not error and db.query(Message.id).filter_by(conversation_id=conversation_id, status="streaming").first():
            error = "上一个问题仍在回答中，请稍后重试"
        if not error:
            previous = (db.query(Message.role, Message.content)
                        .filter_by(conversation_id=conversation_id, status="complete")
                        .order_by(Message.id.desc()).limit(6).all())
            history = [{"role": role, "content": text} for role, text in reversed(previous)]
            db.add(Message(conversation_id=conversation_id, role="user", content=message))
            assistant = Message(conversation_id=conversation_id, role="assistant", content="",
                                status="streaming", model=get_settings().llm_chat_model)
            db.add(assistant)
            db.flush()
            assistant_id = assistant.id
    if error:
        yield {"event": "error", "data": {"message": error}}
        return
    try:
        with sm() as db:
            result = await retrieve(db, message, history)
        yield {"event": "meta", "data": {
            "conversation_id": conversation_id, "message_id": assistant_id,
            "rewritten_query": result.rewritten_query, "matched_entities": result.query_entities,
            "low_confidence": result.low_confidence,
        }}
        generation = time.perf_counter()
        if result.low_confidence:
            for i in range(0, len(LOW_CONFIDENCE_ANSWER), 24):
                parts.append(LOW_CONFIDENCE_ANSWER[i:i + 24])
                yield {"event": "delta", "data": {"content": parts[-1]}}
            content = LOW_CONFIDENCE_ANSWER
        else:
            async for piece in get_llm().chat_stream(build_answer_messages(result, history)):
                parts.append(piece)
                yield {"event": "delta", "data": {"content": piece}}
            if not "".join(parts).strip():
                raise ValueError("模型返回空内容")
            content = sanitize_citations("".join(parts), result)
        result.timings_ms["generation"] = round(1000 * (time.perf_counter() - generation), 2)
        status = "complete"
    except Exception:
        logger.exception("回答生成失败 message_id=%s", assistant_id)
        status = "failed"
    finally:
        latency = round(1000 * (time.perf_counter() - started))
        with sm.begin() as db:
            db.query(Message).filter_by(id=assistant_id, conversation_id=conversation_id, status="streaming").update({
                "content": content or "".join(parts), "status": status, "latency_ms": latency,
                "retrieval_context": result.retrieval_context() if result else None,
                "low_confidence": bool(result and result.low_confidence),
            })
    if status == "failed":
        yield {"event": "error", "data": {"message": "回答生成失败，请稍后重试"}}
        return
    yield {"event": "references", "data": {"items": [] if result.low_confidence else result.references()}}
    yield {"event": "done", "data": {"content": content, "finish_reason": "stop",
                                     "latency_ms": latency, "low_confidence": result.low_confidence}}


def conversation_to_dict(conv: Conversation, with_messages: bool = False, *, admin: bool = False) -> dict:
    data = {"id": conv.id, "title": conv.title, "created_at": conv.created_at.isoformat()}
    if not with_messages:
        return data
    data["messages"] = []
    for msg in sorted(conv.messages, key=lambda x: x.id):
        context = msg.retrieval_context or {}
        # Legacy traces only contain chunk ids. Never substitute potentially changed text.
        references = [c for c in context.get("chunks", []) if "content" in c and "no" in c]
        item = {
            "id": msg.id, "role": msg.role, "content": msg.content, "status": msg.status,
            "references": references if not msg.low_confidence and msg.status == "complete" else [],
            "feedback_rating": next((f.rating for f in msg.feedback if f.status != "dismissed"), None),
            "low_confidence": msg.low_confidence, "model": msg.model, "latency_ms": msg.latency_ms,
            "created_at": msg.created_at.isoformat(),
        }
        if admin:
            item["retrieval_context"] = context
        data["messages"].append(item)
    return data
