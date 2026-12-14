"""实体按类型消歧。关系证据按片段去重，在调用方事务内更新。"""

import difflib
from collections import defaultdict
from dataclasses import asdict, dataclass

from sqlalchemy import select, text
from sqlalchemy.orm import Session, aliased

from app.core.text import normalize_name
from app.db.models import Chunk, Entity, EntityChunk, Relation, RelationEvidence
from app.services.extractor import ExtractionResult
from app.storage.graph_store import GraphStore

FUZZY_THRESHOLD = 0.85


@dataclass
class MergeStats:
    entities_created: int = 0
    entities_merged: int = 0
    relations_created: int = 0
    relations_reinforced: int = 0
    orphans_removed: int = 0

    def as_dict(self) -> dict:
        return asdict(self)


class EntityResolver:
    """优先匹配同类型正式名称，其次是无歧义的别名或相似名。"""

    def __init__(self, graph_store: GraphStore, fuzzy: bool = True) -> None:
        self.fuzzy = fuzzy
        self.names = defaultdict(dict)
        self.aliases = defaultdict(set)
        for nid, attrs in graph_store.graph.nodes(data=True):
            self.register(nid, attrs["name"], attrs["entity_type"], attrs["aliases"])

    def resolve(self, name: str, entity_type: str) -> int | None:
        key = normalize_name(name)
        names = self.names[entity_type]
        if key in names:
            return names[key]
        aliases = self.aliases.get((entity_type, key))
        if aliases:
            return next(iter(aliases)) if len(aliases) == 1 else None
        if not self.fuzzy or not key:
            return None
        best = 0.0
        match = None
        for candidate, eid in names.items():
            score = difflib.SequenceMatcher(None, key, candidate).ratio()
            if score > best:
                best, match = score, eid
            elif score == best:
                match = None
        return match if best >= FUZZY_THRESHOLD else None

    def register(self, entity_id: int, name: str, entity_type: str, aliases: list[str]) -> None:
        self.names[entity_type][normalize_name(name)] = entity_id
        for alias in aliases:
            if key := normalize_name(alias):
                self.aliases[entity_type, key].add(entity_id)


def _refresh_evidence(db: Session, relation_ids: set[int]) -> None:
    """只更新本次变动的边，旧库中尚未重建的边保留原统计。"""
    if not relation_ids:
        return
    db.flush()
    counts = defaultdict(int)
    descriptions = defaultdict(str)
    for rid, description in db.query(RelationEvidence.relation_id, RelationEvidence.description).filter(
        RelationEvidence.relation_id.in_(relation_ids)
    ).order_by(RelationEvidence.chunk_id):
        counts[rid] += 1
        descriptions[rid] = max(descriptions[rid], description, key=len)
    for edge in db.query(Relation).filter(Relation.id.in_(relation_ids)):
        if counts[edge.id]:
            edge.evidence_count = counts[edge.id]
            edge.description = descriptions[edge.id]
        else:
            db.delete(edge)
    db.flush()


def detach_chunks(db: Session, chunk_ids: list[int]) -> None:
    """重建或删除前移除旧溯源。旧库无片段证据的边在两端共现的片段更新时淘汰。"""
    if not chunk_ids:
        return
    old_evidence = db.query(RelationEvidence).filter(RelationEvidence.chunk_id.in_(chunk_ids))
    affected = {rid for rid, in old_evidence.with_entities(RelationEvidence.relation_id)}
    left, right = aliased(EntityChunk), aliased(EntityChunk)
    legacy = (
        select(Relation.id)
        .join(left, left.entity_id == Relation.source_entity_id)
        .join(right, (right.entity_id == Relation.target_entity_id) & (left.chunk_id == right.chunk_id))
        .where(left.chunk_id.in_(chunk_ids), ~Relation.id.in_(select(RelationEvidence.relation_id)))
    )
    affected.update(db.scalars(legacy))
    old_evidence.delete(synchronize_session=False)
    db.query(EntityChunk).filter(EntityChunk.chunk_id.in_(chunk_ids)).delete(synchronize_session=False)
    _refresh_evidence(db, affected)


def apply_extractions(
    db: Session,
    chunks: list[Chunk],
    extractions: list[ExtractionResult | None],
    graph_store: GraphStore,
    *,
    fuzzy: bool = True,
) -> MergeStats:
    """新增片段的归并在同一事务中完成，调用方先移除待替换片段的旧证据。"""
    stats = MergeStats()
    resolver = EntityResolver(graph_store, fuzzy=fuzzy)
    touched: set[int] = set()
    for chunk, ext in zip(chunks, extractions, strict=True):
        if ext is None:
            continue
        local = defaultdict(set)
        for ent in ext.entities:
            eid = resolver.resolve(ent.name, ent.entity_type)
            entity = db.get(Entity, eid) if eid is not None else None
            if entity is None:
                entity = Entity(name=ent.name, entity_type=ent.entity_type, aliases=[])
                db.add(entity)
                db.flush()
                stats.entities_created += 1
            else:
                stats.entities_merged += 1
            entity.description = max(entity.description or "", ent.description, key=len)
            entity.aliases = list(dict.fromkeys([*entity.aliases, *ent.aliases]))
            resolver.register(entity.id, entity.name, entity.entity_type, entity.aliases)
            local[normalize_name(ent.name)].add(entity.id)
            if db.get(EntityChunk, (entity.id, chunk.id)) is None:
                db.add(EntityChunk(entity_id=entity.id, chunk_id=chunk.id))

        for rel in ext.relations:
            sources = local[normalize_name(rel.source)]
            targets = local[normalize_name(rel.target)]
            # 抽取协议的边只有名称。端点有多种类型时无法推断其真实指向。
            if len(sources) != 1 or len(targets) != 1 or sources == targets:
                continue
            key = dict(source_entity_id=next(iter(sources)), relation_type=rel.relation_type,
                       target_entity_id=next(iter(targets)))
            edge = db.query(Relation).filter_by(**key).one_or_none()
            if edge is None:
                edge = Relation(**key)
                db.add(edge)
                db.flush()
                stats.relations_created += 1
            elif db.get(RelationEvidence, (edge.id, chunk.id)) is not None:
                continue
            else:
                stats.relations_reinforced += 1
            db.add(RelationEvidence(relation_id=edge.id, chunk_id=chunk.id, description=rel.description))
            touched.add(edge.id)
    _refresh_evidence(db, touched)
    return stats


def refresh_mentions_and_cleanup(db: Session) -> int:
    """统计支持实体的不同片段数，清理已失去全部来源的实体。"""
    db.flush()
    db.execute(text(
        "UPDATE entities SET mention_count = "
        "(SELECT COUNT(*) FROM entity_chunks WHERE entity_chunks.entity_id = entities.id)"
    ))
    return int(db.execute(text("DELETE FROM entities WHERE mention_count = 0")).rowcount or 0)


def merge_entities_manually(db: Session, source_id: int, target_id: int) -> dict:
    """先处理合并后的重复边和自环，再更新外键，避免触发唯一约束。"""
    if source_id == target_id:
        raise ValueError("不能合并同一实体")
    src = db.get(Entity, source_id)
    tgt = db.get(Entity, target_id)
    if src is None or tgt is None:
        raise ValueError("实体不存在")
    if src.entity_type != tgt.entity_type:
        raise ValueError("只能合并同一类型的实体")

    for link in db.query(EntityChunk).filter_by(entity_id=source_id).all():
        keep = db.get(EntityChunk, (target_id, link.chunk_id))
        if keep is None:
            link.entity_id = target_id
        else:
            keep.mention_count += link.mention_count
            db.delete(link)

    touched = set()
    for edge in db.query(Relation).filter(
        (Relation.source_entity_id == source_id) | (Relation.target_entity_id == source_id)
    ).all():
        source = target_id if edge.source_entity_id == source_id else edge.source_entity_id
        target = target_id if edge.target_entity_id == source_id else edge.target_entity_id
        if source == target:
            db.delete(edge)
            continue
        keep = db.query(Relation).filter_by(
            source_entity_id=source, relation_type=edge.relation_type, target_entity_id=target,
        ).one_or_none()
        if keep is None:
            edge.source_entity_id, edge.target_entity_id = source, target
            continue
        evidence = db.query(RelationEvidence).filter_by(relation_id=edge.id).all()
        for row in evidence:
            duplicate = db.get(RelationEvidence, (keep.id, row.chunk_id))
            if duplicate is None:
                row.relation_id = keep.id
            else:
                duplicate.description = max(duplicate.description, row.description, key=len)
        if evidence:
            touched.add(keep.id)
        db.flush()
        db.delete(edge)

    _refresh_evidence(db, touched)
    tgt.aliases = list(dict.fromkeys([*tgt.aliases, src.name, *src.aliases]))
    tgt.aliases = [alias for alias in tgt.aliases if alias and alias != tgt.name]
    tgt.description = max(tgt.description or "", src.description or "", key=len)
    db.flush()
    db.delete(src)
    removed = refresh_mentions_and_cleanup(db)
    db.commit()
    return {"removed_orphans": removed}
