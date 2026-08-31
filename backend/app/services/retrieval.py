"""增强检索：改写 → 向量召回 → 查询实体匹配 → 图扩展 → RRF 融合 → 上下文组装。

- 向量得分 = cosine × chunk.weight（反馈降权/升权直接生效）
- 图召回 chunk 得分 = Σ(entity.weight × mention_count)
- RRF：score(d) = Σ 1/(k + rank_i(d))，两路列表融合
- 低置信：top_cosine < 阈值 且 图扩展零命中 → 致歉话术 + 落库供缺口分析
"""

from dataclasses import dataclass, field

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import get_logger
from app.core.text import normalize_name
from app.db.models import Chunk, Document, Entity, EntityChunk, Relation
from app.llm import prompts
from app.llm.client import BaseLLMClient, get_llm
from app.storage import runtime

logger = get_logger(__name__)


@dataclass
class RetrievedChunk:
    chunk_id: int
    content: str
    heading_path: str
    document_id: int
    document_title: str
    cosine: float | None = None
    rrf: float = 0.0
    via_graph: bool = False
    no: int = 0  # 引用编号（组装时分配）


@dataclass
class RetrievalResult:
    rewritten_query: str
    original_query: str
    query_entities: list[dict] = field(default_factory=list)
    chunks: list[RetrievedChunk] = field(default_factory=list)
    graph_entities: list[dict] = field(default_factory=list)
    graph_relations: list[dict] = field(default_factory=list)
    top_cosine: float = 0.0
    low_confidence: bool = False
    context_chars: int = 0

    def references(self) -> list[dict]:
        return [
            {
                "no": c.no,
                "chunk_id": c.chunk_id,
                "document_id": c.document_id,
                "document_title": c.document_title,
                "heading_path": c.heading_path,
                "content": c.content,
                "rrf": round(c.rrf, 4),
                "cosine": round(c.cosine, 4) if c.cosine is not None else None,
                "via_graph": c.via_graph,
            }
            for c in self.chunks
        ]

    def retrieval_context(self) -> dict:
        """落库到 messages.retrieval_context 的完整快照。"""
        return {
            "rewritten_query": self.rewritten_query,
            "query_entities": self.query_entities,
            "chunks": [
                {
                    "chunk_id": c.chunk_id,
                    "rrf": round(c.rrf, 4),
                    "cosine": round(c.cosine, 4) if c.cosine is not None else None,
                    "via_graph": c.via_graph,
                }
                for c in self.chunks
            ],
            "entities": self.graph_entities,
            "relations": self.graph_relations,
            "top_cosine": round(self.top_cosine, 4),
            "low_confidence": self.low_confidence,
        }


# ============================================================
# 各阶段
# ============================================================
async def rewrite_query(llm: BaseLLMClient, query: str, history: list[dict]) -> str:
    """多轮改写；失败退回原问。"""
    settings = get_settings()
    if not settings.enable_query_rewrite or not history:
        return query
    history_text = "\n".join(
        f"{'用户' if m['role'] == 'user' else '客服'}：{m['content'][:100]}" for m in history[-4:]
    )
    try:
        raw = await llm.chat(
            [
                {"role": "system", "content": prompts.REWRITE_SYSTEM_PROMPT},
                {"role": "user", "content": prompts.REWRITE_USER_TEMPLATE.format(
                    history=history_text or "（无）", question=query
                )},
            ],
            model=settings.llm_extract_model,
            temperature=0.0,
        )
        return raw.strip().strip('"“”') or query
    except Exception:
        logger.warning("query 改写失败，使用原问题")
        return query


async def extract_query_entities(llm: BaseLLMClient, query: str) -> list[str]:
    try:
        raw = await llm.chat_json(
            prompts.QUERY_ENTITIES_SYSTEM_PROMPT, query,
            model=get_settings().llm_extract_model, temperature=0.0,
        )
        items = raw.get("entities") or []
        return [str(x).strip() for x in items if str(x).strip()][:8]
    except Exception:
        logger.warning("查询实体抽取失败")
        return []


def match_graph_entities(candidates: list[str], top_n: int) -> list[dict]:
    """候选词 → 图实体：精确别名优先，中文子串包含兜底。"""
    graph_store = runtime.get_graph()
    matched: list[dict] = []
    seen: set[int] = set()
    for cand in candidates:
        norm = normalize_name(cand)
        if not norm:
            continue
        # 1) 精确命中（规范名或别名）
        eid = graph_store.resolve(cand)
        if eid is None and len(norm) >= 2:
            # 2) 子串包含（中文友好）
            for nid, attrs in graph_store.graph.nodes(data=True):
                names = [normalize_name(attrs.get("name", ""))] + [
                    normalize_name(a) for a in attrs.get("aliases", [])
                ]
                if any(norm in n for n in names if n):
                    eid = nid
                    break
        if eid is not None and eid not in seen:
            seen.add(eid)
            info = graph_store.node_info(eid) or {}
            matched.append({"id": eid, "name": info.get("name", cand), "entity_type": info.get("entity_type")})
        if len(matched) >= top_n:
            break
    return matched


def vector_recall(db: Session, query_vec: np.ndarray) -> list[dict]:
    """向量召回：cosine × chunk.weight。"""
    settings = get_settings()
    vector_store = runtime.get_vector()
    weights = dict(db.execute(select(Chunk.id, Chunk.weight)).all())
    hits = vector_store.search(query_vec, top_k=settings.retrieval_vector_top_k, weights=weights)
    return hits


def graph_recall(db: Session, seed_ids: list[int]) -> tuple[list[dict], list[dict], list[dict]]:
    """图扩展：seed 一跳邻居 → 关联 chunk；同时产出实体卡与三元组。"""
    settings = get_settings()
    graph_store = runtime.get_graph()

    neighbor_ids: set[int] = set(seed_ids)
    for eid in seed_ids:
        for row in graph_store.neighbors(eid, settings.graph_neighbor_limit):
            neighbor_ids.add(row["other_id"])

    # 关联 chunk 得分 = Σ(entity.weight × mention_count)
    chunk_score: dict[int, float] = {}
    if neighbor_ids:
        rows = (
            db.query(EntityChunk, Entity)
            .join(Entity, EntityChunk.entity_id == Entity.id)
            .filter(EntityChunk.entity_id.in_(list(neighbor_ids)))
            .all()
        )
        for link, entity in rows:
            chunk_score[link.chunk_id] = chunk_score.get(link.chunk_id, 0.0) + (
                entity.weight * link.mention_count
            )
    ranked = sorted(chunk_score.items(), key=lambda kv: kv[1], reverse=True)[:12]
    hits = [{"chunk_id": cid, "graph_score": score} for cid, score in ranked]

    # 实体卡（seed 优先，补邻居，≤8）
    cards: list[dict] = []
    card_ids = list(seed_ids) + [nid for nid in neighbor_ids if nid not in seed_ids]
    for nid in card_ids[:8]:
        info = graph_store.node_info(nid)
        if info:
            cards.append({
                "id": nid, "name": info["name"], "entity_type": info.get("entity_type"),
                "description": info.get("description", ""), "aliases": info.get("aliases", []),
            })

    # 三元组（集合内实体的边，按 evidence_count 降序，≤12）
    triples: list[dict] = []
    seen_edges: set[tuple] = set()
    for eid in card_ids:
        for row in graph_store.neighbors(eid, settings.graph_neighbor_limit):
            src = eid if row["direction"] == "out" else row["other_id"]
            tgt = row["other_id"] if row["direction"] == "out" else eid
            key = (src, row["relation_type"], tgt)
            if key in seen_edges or src not in neighbor_ids or tgt not in neighbor_ids:
                continue
            seen_edges.add(key)
            triples.append({"source": src, "target": tgt, "type": row["relation_type"],
                            "description": row["description"], "evidence_count": row["evidence_count"]})
    triples.sort(key=lambda t: t["evidence_count"], reverse=True)
    triples = triples[:12]
    # 补名称
    for t in triples:
        for side in ("source", "target"):
            info = graph_store.node_info(t[side])
            t[f"{side}_name"] = info["name"] if info else "?"
    return hits, cards, triples


def rrf_fuse(list_a: list[int], list_b: list[int], k: int) -> list[tuple[int, float]]:
    """RRF 融合两路召回，返回按融合分降序的 (chunk_id, score)。"""
    scores: dict[int, float] = {}
    for rank, cid in enumerate(list_a):
        scores[cid] = scores.get(cid, 0.0) + 1.0 / (k + rank + 1)
    for rank, cid in enumerate(list_b):
        scores[cid] = scores.get(cid, 0.0) + 1.0 / (k + rank + 1)
    return sorted(scores.items(), key=lambda kv: kv[1], reverse=True)


# ============================================================
# 主入口
# ============================================================
async def retrieve(db: Session, query: str, history: list[dict]) -> RetrievalResult:
    settings = get_settings()
    llm = get_llm()

    result = RetrievalResult(rewritten_query=query, original_query=query)

    # 1) 改写
    result.rewritten_query = await rewrite_query(llm, query, history)

    # 2) 向量召回
    query_vec = (await llm.embed([result.rewritten_query]))[0]
    vec_hits = vector_recall(db, query_vec)
    result.top_cosine = vec_hits[0]["cosine"] if vec_hits else 0.0
    vec_map = {h["chunk_id"]: h for h in vec_hits[:8]}
    list_a = list(vec_map.keys())

    # 3) 查询实体 → 图扩展
    candidates = await extract_query_entities(llm, result.rewritten_query)
    result.query_entities = match_graph_entities(candidates, settings.graph_entity_top_n)
    graph_hits, cards, triples = graph_recall(db, [e["id"] for e in result.query_entities])
    result.graph_entities = cards
    result.graph_relations = triples
    graph_map = {h["chunk_id"]: h for h in graph_hits}
    list_b = list(graph_map.keys())

    # 4) RRF 融合 + 预算截断 + 组装 RetrievedChunk（带编号）
    fused = rrf_fuse(list_a, list_b, settings.rrf_k)
    total_chars = 0
    no = 0
    for cid, score in fused:
        row = (
            db.query(Chunk, Document)
            .join(Document, Chunk.document_id == Document.id)
            .filter(Chunk.id == cid)
            .one_or_none()
        )
        if row is None:
            continue
        chunk, document = row
        if len(result.chunks) >= settings.context_max_chunks:
            break
        if total_chars + chunk.char_count > settings.context_max_chars and result.chunks:
            break
        no += 1
        total_chars += chunk.char_count
        vh = vec_map.get(cid)
        result.chunks.append(
            RetrievedChunk(
                chunk_id=cid,
                content=chunk.content,
                heading_path=chunk.heading_path,
                document_id=document.id,
                document_title=document.title,
                cosine=vh["cosine"] if vh else None,
                rrf=score,
                via_graph=cid in graph_map and cid not in vec_map,
                no=no,
            )
        )
    result.context_chars = total_chars

    # 6) 低置信判定：无图召回 + 向量分低
    result.low_confidence = (
        not list_b and (result.top_cosine < settings.low_confidence_threshold or not result.chunks)
    )
    return result


def build_answer_messages(result: RetrievalResult, history: list[dict]) -> list[dict]:
    """组装发给问答模型的 messages。"""
    parts: list[str] = []

    if result.graph_entities:
        lines = [prompts.GRAPH_CONTEXT_HEADER]
        for e in result.graph_entities[:8]:
            desc = f"：{e['description']}" if e.get("description") else ""
            aliases = f"（别名：{'、'.join(e['aliases'][:4])}）" if e.get("aliases") else ""
            lines.append(f"实体：{e['name']}({e['entity_type']}){desc}{aliases}")
        for t in result.graph_relations[:12]:
            lines.append(f"关系：{t['source_name']} -{t['type']}-> {t['target_name']}")
        parts.append("\n".join(lines))

    if result.chunks:
        lines = [prompts.CONTEXT_HEADER]
        for c in result.chunks:
            lines.append(prompts.CONTEXT_CHUNK_TEMPLATE.format(
                no=c.no, heading_path=c.heading_path or c.document_title, content=c.content
            ))
        parts.append("\n".join(lines))

    if history:
        lines = [prompts.HISTORY_HEADER]
        for m in history[-6:]:
            role = "用户" if m["role"] == "user" else "客服"
            lines.append(f"{role}：{m['content'][:200]}")
        parts.append("\n".join(lines))

    user_content = "\n\n".join(parts) + f"\n\n【问题】{result.rewritten_query}"
    return [
        {"role": "system", "content": prompts.CHAT_SYSTEM_PROMPT},
        {"role": "user", "content": user_content},
    ]
