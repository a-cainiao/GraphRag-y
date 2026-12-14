"""增强检索：改写 → 向量召回 → 查询实体匹配 → 图扩展 → RRF 融合 → 上下文组装。

- 向量得分 = cosine × chunk.weight（反馈降权/升权直接生效）
- 图召回 chunk 得分 = Σ(entity.weight × mention_count)
- RRF：score(d) = Σ 1/(k + rank_i(d))，两路列表融合
- 低置信：top_cosine < 阈值 且 图扩展零命中 → 致歉话术 + 落库供缺口分析
"""

import asyncio
from dataclasses import dataclass, field
from time import perf_counter

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import get_logger
from app.core.text import normalize_name
from app.db.models import Chunk, Document, Entity, EntityChunk
from app.services import lexical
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
    bm25: float = 0.0
    score: float = 0.0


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
    timings_ms: dict[str, float] = field(default_factory=dict)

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
                "score": round(c.score, 5),
                "bm25": round(c.bm25, 4),
            }
            for c in self.chunks
        ]

    def retrieval_context(self) -> dict:
        """落库到 messages.retrieval_context 的完整快照。"""
        return {
            "rewritten_query": self.rewritten_query,
            "query_entities": self.query_entities,
            "chunks": self.references(),
            "timings_ms": self.timings_ms,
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
        ids = graph_store.resolve_all(cand)
        if not ids and len(norm) >= 2:
            # 2) 子串包含（中文友好）
            for nid, attrs in graph_store.graph.nodes(data=True):
                names = [normalize_name(attrs.get("name", ""))] + [
                    normalize_name(a) for a in attrs.get("aliases", [])
                ]
                if any(norm in n for n in names if n):
                    ids = [nid]
                    break
        for eid in ids:
            if eid in seen or len(matched) >= top_n:
                continue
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
    frontier = list(seed_ids)
    for _ in range(settings.graph_hops):
        reached = {row["other_id"] for eid in frontier
                   for row in graph_store.neighbors(eid, settings.graph_neighbor_limit)}
        frontier = sorted(reached - neighbor_ids)[:100]
        neighbor_ids.update(frontier)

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
    card_ids = list(seed_ids) + sorted(neighbor_ids.difference(seed_ids))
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
def _relevance(chunk: RetrievedChunk, query_terms: set[str], max_bm25: float, weight: float,
               entities: list[dict]) -> float:
    """Local second pass. Combine normalized evidence with title and question coverage."""
    head = chunk.heading_path.rsplit(">", 1)[-1]
    n = max(1, len(query_terms))
    title_terms = lexical.terms(head)
    heading = len(title_terms & query_terms) / max(n, len(title_terms))
    coverage = len(lexical.terms(chunk.content) & query_terms) / n
    entity_match = sum(e["name"] in chunk.content for e in entities) / max(1, len(entities))
    # A Q&A pair mentioning the term only in the answer is weaker than an on-topic question.
    question = chunk.content.splitlines()[0] if chunk.content.startswith(("Q：", "Q:")) else None
    on_topic = not question or bool(query_terms.intersection(lexical.terms(question)))
    score = (.22 * max(0, chunk.cosine or 0) + .22 * chunk.bm25 / max(1, max_bm25)
             + .52 * heading + .32 * coverage + .12 * entity_match + chunk.rrf)
    if not on_topic:
        score *= .72
    return score * weight


async def retrieve(db: Session, query: str, history: list[dict]) -> RetrievalResult:
    settings = get_settings()
    llm = get_llm()
    result = RetrievalResult(rewritten_query=query, original_query=query)
    start = perf_counter()
    result.rewritten_query = await rewrite_query(llm, query, history)
    rewritten = result.rewritten_query
    rewritten_at = perf_counter()
    result.timings_ms["rewrite"] = round(1000 * (rewritten_at - start), 2)
    vectors, candidates = await asyncio.gather(
        llm.embed([rewritten]), extract_query_entities(llm, rewritten), return_exceptions=True)
    modeled_at = perf_counter()
    result.timings_ms["embedding_and_entities"] = round(1000 * (modeled_at - rewritten_at), 2)
    if isinstance(candidates, BaseException):
        raise candidates
    if isinstance(vectors, BaseException):
        if not isinstance(vectors, Exception):
            raise vectors
        logger.warning("向量查询不可用，使用关键词和图谱")
        vec_hits = []
    else:
        vec_hits = vector_recall(db, vectors[0])
    vec_map = {hit["chunk_id"]: hit for hit in vec_hits}
    result.top_cosine = max((hit["cosine"] for hit in vec_hits), default=0.0)
    result.query_entities = match_graph_entities(candidates, settings.graph_entity_top_n)
    graph_hits, result.graph_entities, result.graph_relations = graph_recall(
        db, [e["id"] for e in result.query_entities])
    graph_ids = [hit["chunk_id"] for hit in graph_hits]
    bm25 = lexical.search(db, rewritten, settings.retrieval_vector_top_k) if settings.enable_bm25 else {}
    fused = dict(rrf_fuse(list(vec_map), graph_ids, settings.rrf_k))
    for rank, cid in enumerate(bm25, 1):
        fused[cid] = fused.get(cid, 0) + 1 / (settings.rrf_k + rank)

    rows = db.execute(
        select(Chunk.id, Chunk.content, Chunk.heading_path, Chunk.document_id, Document.title, Chunk.weight)
        .join(Document, Chunk.document_id == Document.id).where(Chunk.id.in_(fused))
    )
    query_terms = lexical.terms(rewritten)
    highest = max(bm25.values(), default=0)
    ranked = []
    for cid, content, path, did, title, weight in rows:
        item = RetrievedChunk(chunk_id=cid, document_id=did, document_title=title,
                              heading_path=path or "", content=content, rrf=fused[cid],
                              cosine=vec_map.get(cid, {}).get("cosine"),
                              via_graph=cid in graph_ids, bm25=bm25.get(cid, 0))
        item.score = (_relevance(item, query_terms, highest, weight, result.query_entities)
                      if settings.enable_rerank else item.rrf)
        ranked.append(item)

    for item in sorted(ranked, key=lambda c: (-c.score, -c.rrf, c.chunk_id)):
        if len(result.chunks) >= settings.context_max_chunks:
            break
        if result.chunks and result.context_chars + len(item.content) > settings.context_max_chars:
            continue
        item.no = len(result.chunks) + 1
        result.context_chars += len(item.content)
        result.chunks.append(item)

    # A generic graph edge alone is insufficient for a long, unrelated question.
    supported = any(
        len(query_terms & lexical.terms(c.content + " " + c.heading_path)) >= max(1, len(query_terms) * .40)
        for c in result.chunks if c.bm25 or c.via_graph
    )
    result.low_confidence = not result.chunks or (
        result.top_cosine < settings.low_confidence_threshold and not supported
    )
    if isinstance(vectors, Exception) and result.low_confidence:
        raise vectors
    result.timings_ms["search"] = round(1000 * (perf_counter() - modeled_at), 2)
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
