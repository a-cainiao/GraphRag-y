"""Administrator-only conversation traces and validated, non-secret runtime options."""
import asyncio
from time import perf_counter
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.core.config import Settings, get_settings
from app.db.models import Conversation, Message, RuntimeSetting
from app.llm.client import get_llm
from app.services.chat import conversation_to_dict

router = APIRouter(prefix="/admin", tags=["operations"])


class Options(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    llm_chat_model: str = Field(min_length=1, max_length=128)
    llm_extract_model: str = Field(min_length=1, max_length=128)
    enable_query_rewrite: bool
    enable_bm25: bool
    enable_rerank: bool
    low_confidence_threshold: float = Field(ge=0, le=1)
    retrieval_vector_top_k: int = Field(ge=1, le=100)
    context_max_chunks: int = Field(ge=1, le=20)
    graph_hops: int = Field(ge=1, le=2)


def apply_options(settings: Settings, changes: dict) -> None:
    options = Options.model_validate({**settings.model_dump(include=set(Options.model_fields)), **changes})
    for key, value in options.model_dump().items():
        setattr(settings, key, value)


def load_options(db: Session, settings: Settings) -> None:
    row = db.get(RuntimeSetting, "options")
    if row:
        apply_options(settings, row.value)


@router.get("/settings")
def read_options() -> dict:
    settings = get_settings()
    url = urlsplit(settings.llm_base_url)
    return {
        **settings.model_dump(include=set(Options.model_fields)),
        "llm_mock": settings.llm_mock,
        "llm_base_url": url._replace(netloc=url.netloc.split("@")[-1], query="", fragment="").geturl(),
        "llm_embedding_model": settings.llm_embedding_model,
        "llm_embedding_dim": settings.llm_embedding_dim,
    }


@router.patch("/settings")
async def update_options(changes: dict, db: Session = Depends(get_db)) -> dict:
    settings = get_settings()
    row = db.get(RuntimeSetting, "options")
    values = {**(row.value if row else {}), **changes}
    try:
        # Validate before saving. Only changed fields override the environment on restart.
        candidate = settings.model_copy()
        apply_options(candidate, values)
    except ValueError as exc:
        raise HTTPException(422, "请检查参数名称、模型名称和数值范围") from exc
    db.merge(RuntimeSetting(name="options", value=candidate.model_dump(include=set(values))))
    db.commit()
    apply_options(settings, values)
    return read_options()


@router.post("/settings/test")
async def test_connection() -> dict:
    start = perf_counter()
    llm = get_llm()
    settings = get_settings()
    try:
        async with asyncio.timeout(min(settings.llm_timeout, 25)):
            vectors = await llm.embed(["连接测试"])
            if len(vectors[0]) != settings.llm_embedding_dim:
                raise HTTPException(502, "向量维度与配置不符")
            for model in dict.fromkeys([settings.llm_chat_model, settings.llm_extract_model]):
                await llm.chat([{"role": "user", "content": "请只回复 OK"}], model=model)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(502, "连接失败，请检查模型地址、密钥和模型名称") from exc
    return {"ok": True, "llm_mock": settings.llm_mock, "latency_ms": round(1000 * (perf_counter() - start))}


@router.get("/conversations")
def conversations(q: str = Query("", max_length=100), page: int = Query(1, ge=1),
                  size: int = Query(20, ge=1, le=100), db: Session = Depends(get_db)) -> dict:
    query = db.query(Conversation)
    if q.strip():
        query = query.filter(Conversation.title.contains(q.strip(), autoescape=True) |
                             Conversation.messages.any(Message.content.contains(q.strip(), autoescape=True)))
    total = query.count()
    rows = (query.outerjoin(Message).add_columns(func.count(Message.id)).group_by(Conversation.id)
            .order_by(Conversation.id.desc()).offset((page - 1) * size).limit(size))
    return {"total": total, "items": [{**conversation_to_dict(c), "message_count": n} for c, n in rows]}


@router.get("/conversations/{conversation_id}")
def trace(conversation_id: int, db: Session = Depends(get_db)) -> dict:
    conv = db.get(Conversation, conversation_id)
    if not conv:
        raise HTTPException(404, "会话不存在")
    return conversation_to_dict(conv, with_messages=True, admin=True)
