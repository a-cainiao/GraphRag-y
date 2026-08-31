"""实体归并与图谱增量更新（单事务）。

合并策略（不走 LLM 二次调用）：
1. 规范化精确命中（NFKC/去空格引号/拉丁小写）→ 并入（别名并集、描述取长）
2. 未命中且开启模糊合并 → 同类型实体 difflib ratio ≥ 0.85 → 并入为命中
3. 否则新建实体
关系按 (source, type, target) 唯一冲突 → evidence_count+1、描述取长。
事务末尾：mention_count 重算 + 零提及孤儿清理（关系随外键级联删除）。
"""

import difflib
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.core.text import normalize_name
from app.db.models import Chunk, Entity, EntityChunk, Relation
from app.services.extractor import ExtractionResult
from app.storage.graph_store import GraphStore

logger = get_logger(__name__)

FUZZY_THRESHOLD = 0.85


@dataclass
class MergeStats:
    entities_created: int = 0
    entities_merged: int = 0
    relations_created: int = 0
    relations_reinforced: int = 0
    orphans_removed: int = 0

    def as_dict(self) -> dict:
        return {
            "entities_created": self.entities_created,
            "entities_merged": self.entities_merged,
            "relations_created": self.relations_created,
            "relations_reinforced": self.relations_reinforced,
            "orphans_removed": self.orphans_removed,
        }


class EntityResolver:
    """事务内实体解析：内存别名表（启动加载 + 本事务新增）。"""

    def __init__(self, graph_store: GraphStore, fuzzy: bool = True) -> None:
        self.fuzzy = fuzzy
        self._alias_map: dict[str, int] = dict(graph_store.alias_map)
        # entity_type -> [(id, 规范化名)]，用于同类型模糊匹配
        self._by_type: dict[str, list[tuple[int, str]]] = {}
        for nid, attrs in graph_store.graph.nodes(data=True):
            etype = attrs.get("entity_type", "")
            self._by_type.setdefault(etype, []).append((nid, normalize_name(attrs.get("name", ""))))

    def resolve_exact(self, name: str) -> int | None:
        return self._alias_map.get(normalize_name(name))

    def resolve(self, name: str, entity_type: str) -> int | None:
        key = normalize_name(name)
        hit = self._alias_map.get(key)
        if hit is not None:
            return hit
        if self.fuzzy and key:
            for eid, norm in self._by_type.get(entity_type, []):
                if norm and difflib.SequenceMatcher(None, key, norm).ratio() >= FUZZY_THRESHOLD:
                    return eid
        return None

    def register(self, entity_id: int, name: str, entity_type: str, aliases: list[str]) -> None:
        self._alias_map[normalize_name(name)] = entity_id
        for a in aliases:
            k = normalize_name(a)
            if k:
                self._alias_map.setdefault(k, entity_id)
        self._by_type.setdefault(entity_type, []).append((entity_id, normalize_name(name)))


def apply_extractions(
    db: Session,
    chunks: list[Chunk],
    extractions: list[ExtractionResult | None],
    graph_store: GraphStore,
    *,
    fuzzy: bool = True,
) -> MergeStats:
    """把各 chunk 的抽取结果归并入库（须在事务内、chunks 已 flush 有 id）。"""
    stats = MergeStats()
    resolver = EntityResolver(graph_store, fuzzy=fuzzy)

    def get_or_create(name: str, etype: str, description: str, aliases: list[str]) -> int:
        eid = resolver.resolve(name, etype)
        if eid is not None:
            e = db.get(Entity, eid)
            if e is None:  # 别名表指向已删实体（理论上不会），重建
                e = Entity(name=name, entity_type=etype)
                db.add(e)
                db.flush()
                eid = e.id
            if description and len(description) > len(e.description or ""):
                e.description = description
            fresh = [a for a in aliases if a not in (e.aliases or [])]
            if fresh:
                e.aliases = list(e.aliases or []) + fresh
                resolver.register(e.id, e.name, e.entity_type, fresh)
            db.add(e)
            stats.entities_merged += 1
            return e.id
        e = Entity(
            name=name, entity_type=etype, description=description or "", aliases=list(aliases)
        )
        db.add(e)
        db.flush()
        resolver.register(e.id, name, etype, aliases)
        stats.entities_created += 1
        return e.id

    for chunk, ext in zip(chunks, extractions, strict=False):
        if ext is None or not chunk.id:
            continue
        local: dict[str, int] = {}
        for ent in ext.entities:
            eid = get_or_create(ent.name, ent.entity_type, ent.description, ent.aliases)
            local[normalize_name(ent.name)] = eid
            link = (
                db.query(EntityChunk)
                .filter_by(entity_id=eid, chunk_id=chunk.id)
                .one_or_none()
            )
            if link is not None:
                link.mention_count += 1
                db.add(link)
            else:
                db.add(EntityChunk(entity_id=eid, chunk_id=chunk.id, mention_count=1))

        for rel in ext.relations:
            src_id = local.get(normalize_name(rel.source)) or resolver.resolve_exact(rel.source)
            tgt_id = local.get(normalize_name(rel.target)) or resolver.resolve_exact(rel.target)
            if not src_id or not tgt_id or src_id == tgt_id:
                continue
            existing = (
                db.query(Relation)
                .filter_by(
                    source_entity_id=src_id,
                    relation_type=rel.relation_type,
                    target_entity_id=tgt_id,
                )
                .one_or_none()
            )
            if existing is not None:
                existing.evidence_count += 1
                if len(rel.description) > len(existing.description or ""):
                    existing.description = rel.description
                db.add(existing)
                stats.relations_reinforced += 1
            else:
                db.add(
                    Relation(
                        source_entity_id=src_id,
                        target_entity_id=tgt_id,
                        relation_type=rel.relation_type,
                        description=rel.description,
                    )
                )
                stats.relations_created += 1

    return stats


def refresh_mentions_and_cleanup(db: Session) -> int:
    """重算全部实体 mention_count，删除零提及孤儿（关系随外键级联）。"""
    db.execute(
        text(
            "UPDATE entities SET mention_count = "
            "(SELECT COUNT(*) FROM entity_chunks WHERE entity_chunks.entity_id = entities.id)"
        )
    )
    db.flush()
    removed = db.execute(text("DELETE FROM entities WHERE mention_count = 0")).rowcount or 0
    return int(removed)


def merge_entities_manually(db: Session, source_id: int, target_id: int) -> dict:
    """管理台手工合并：source 并入 target（别名并入、提及求和、关系重定向）。"""
    if source_id == target_id:
        raise ValueError("不能合并同一实体")
    src = db.get(Entity, source_id)
    tgt = db.get(Entity, target_id)
    if src is None or tgt is None:
        raise ValueError("实体不存在")

    # 1) 溯源合并（同 chunk 的重复行 mention_count 相加）
    moved = db.query(EntityChunk).filter_by(entity_id=source_id).all()
    for link in moved:
        keep = (
            db.query(EntityChunk)
            .filter_by(entity_id=target_id, chunk_id=link.chunk_id)
            .one_or_none()
        )
        if keep is not None:
            keep.mention_count += link.mention_count
            db.delete(link)
        else:
            link.entity_id = target_id
            db.add(link)

    # 2) 关系重定向（与 target 已有同型关系合并 evidence）
    for rel in db.query(Relation).filter(
        (Relation.source_entity_id == source_id) | (Relation.target_entity_id == source_id)
    ).all():
        if rel.source_entity_id == source_id:
            rel.source_entity_id = target_id
        if rel.target_entity_id == source_id:
            rel.target_entity_id = target_id
        dup = (
            db.query(Relation)
            .filter(
                Relation.id != rel.id,
                Relation.source_entity_id == rel.source_entity_id,
                Relation.relation_type == rel.relation_type,
                Relation.target_entity_id == rel.target_entity_id,
            )
            .one_or_none()
        )
        if dup is not None:
            rel.evidence_count += dup.evidence_count
            db.delete(dup)
        db.add(rel)

    # 3) 别名并入
    merged_aliases = list(tgt.aliases or [])
    for a in [src.name] + list(src.aliases or []):
        if a and a not in merged_aliases and a != tgt.name:
            merged_aliases.append(a)
    tgt.aliases = merged_aliases
    if len(src.description or "") > len(tgt.description or ""):
        tgt.description = src.description
    db.add(tgt)
    db.delete(src)
    db.flush()
    removed = refresh_mentions_and_cleanup(db)
    db.commit()
    # 内存图重建由调用方（admin API）负责：graph_store.rebuild(sessionmaker)
    return {"removed_orphans": removed}
