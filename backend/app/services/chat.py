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

from sqlalchemy.orm import Session, sessionmaker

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

CITATION_RE = re.compile(r"\[(\d+)\]")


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


def _get_or_create_conversation(db: Session, conversation_id: int | None, first_message: str) -> Conversation:
    if conversation_id is not None:
        conv = db.get(Conversation, conversation_id)
        if conv is not None:
            return conv
    conv = Conversation(title=(first_message or "新会话")[:20])
    db.add(conv)
    db.flush()
    return conv


async def stream_chat(
    sm: sessionmaker,
    *,
    conversation_id: int | None,
    message: str,
) -> AsyncIterator[dict]:
    """完整对话流程，产出 SSE 事件字典。"""
    settings = get_settings()
    started = time.perf_counter()

    db = sm()
    try:
        conv = _get_or_create_conversation(db, conversation_id, message)
        db.add(Message(conversation_id=conv.id, role="user", content=message))
        db.commit()

        history_rows = (
            db.query(Message)
            .filter(Message.conversation_id == conv.id)
            .order_by(Message.id.desc())
            .limit(7)  # 最近 7 条（含刚存的当前问题）
            .all()
        )
        history = [{"role": m.role, "content": m.content} for m in reversed(history_rows)][:-1]

        # 占位的 assistant 消息（流结束时回填内容）
        assistant = Message(
            conversation_id=conv.id, role="assistant", content="",
            low_confidence=False, model=settings.llm_chat_model,
        )
        db.add(assistant)
        db.commit()

        result = await retrieve(db, message, history)

        yield {
            "event": "meta",
            "data": {
                "conversation_id": conv.id,
                "message_id": assistant.id,
                "rewritten_query": result.rewritten_query,
                "matched_entities": result.query_entities,
                "low_confidence": result.low_confidence,
            },
        }

        if result.low_confidence:
            content = LOW_CONFIDENCE_ANSWER
            for i in range(0, len(content), 24):
                yield {"event": "delta", "data": {"content": content[i : i + 24]}}
        else:
            llm = get_llm()
            messages = build_answer_messages(result, history)
            chunks: list[str] = []
            try:
                async for piece in llm.chat_stream(messages):
                    chunks.append(piece)
                    yield {"event": "delta", "data": {"content": piece}}
            except Exception as exc:
                logger.exception("流式生成失败")
                yield {"event": "error", "data": {"message": f"生成失败：{exc}"}}
                content = "".join(chunks)
                assistant.content = content
                assistant.retrieval_context = result.retrieval_context()
                assistant.low_confidence = result.low_confidence
                assistant.latency_ms = int((time.perf_counter() - started) * 1000)
                db.add(assistant)
                db.commit()
                return
            content = sanitize_citations("".join(chunks), result)

        # 低置信致歉时不展示引用（口径一致）；完整命中快照仍在 retrieval_context 落库供后台分析
        yield {
            "event": "references",
            "data": {"items": [] if result.low_confidence else result.references()},
        }

        latency_ms = int((time.perf_counter() - started) * 1000)
        assistant.content = content
        assistant.retrieval_context = result.retrieval_context()
        assistant.low_confidence = result.low_confidence
        assistant.latency_ms = latency_ms
        db.add(assistant)
        db.commit()

        yield {
            "event": "done",
            "data": {
                "finish_reason": "stop",
                "latency_ms": latency_ms,
                "low_confidence": result.low_confidence,
            },
        }
    finally:
        db.close()


def conversation_to_dict(conv: Conversation, with_messages: bool = False) -> dict:
    data = {
        "id": conv.id,
        "title": conv.title,
        "created_at": conv.created_at.isoformat(),
    }
    if with_messages:
        data["messages"] = [
            {
                "id": m.id,
                "role": m.role,
                "content": m.content,
                "retrieval_context": m.retrieval_context,
                "low_confidence": m.low_confidence,
                "model": m.model,
                "latency_ms": m.latency_ms,
                "created_at": m.created_at.isoformat(),
            }
            for m in sorted(conv.messages, key=lambda x: x.id)
        ]
    return data
