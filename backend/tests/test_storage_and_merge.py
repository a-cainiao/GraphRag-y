"""归并与存储：实体解析 / 模糊合并 / 孤儿清理 / RRF / 向量检索。"""

import numpy as np

from app.core.text import normalize_name
from app.db.base import init_db_engine, session_factory
from app.db.models import Base, Chunk, Document, Entity, Relation
from app.services.extractor import ExtractionResult, ExtractedEntity, ExtractedRelation
from app.services.merger import apply_extractions, refresh_mentions_and_cleanup
from app.services.retrieval import rrf_fuse
from app.storage.graph_store import GraphStore
from app.storage.vector_store import VectorStore


def test_normalize_name():
    assert normalize_name(" Ａｍｅ ") == "ame"           # 全角 + 空格 + 小写
    assert normalize_name("华董汇") == normalize_name("华 董汇") == "华董汇"
    assert normalize_name("") == ""


def test_rrf_fuse():
    a = [1, 2, 3]
    b = [2, 4, 1]
    fused = rrf_fuse(a, b, k=60)
    ids = [cid for cid, _ in fused]
    # 双路命中的 chunk 融合分最高
    assert ids[0] == 2
    assert set(ids) == {1, 2, 3, 4}
    scores = [s for _, s in fused]
    assert scores == sorted(scores, reverse=True)


def test_vector_store_search_with_weights():
    store = VectorStore(dim=8)
    base = np.zeros(8, dtype=np.float32)
    base[0] = 1.0
    other = np.zeros(8, dtype=np.float32)
    other[1] = 1.0
    store.add(1, base)
    store.add(2, other)
    store.add(3, base)  # 与 chunk1 同向

    q = base.copy()
    hits = store.search(q, top_k=3, weights={1: 0.2})  # chunk1 被差评降权
    assert hits[0]["chunk_id"] == 3
    assert hits[0]["score"] > 0
    # 同向的 chunk1 因权重低于 chunk3
    c1 = next(h for h in hits if h["chunk_id"] == 1)
    c3 = next(h for h in hits if h["chunk_id"] == 3)
    assert c1["score"] < c3["score"]

    store.remove([3])
    assert store.count == 2


class _MergeHarness:
    """构造内存 SQLite + 内存图，跑归并。"""

    def __init__(self, tmp_path):
        engine = init_db_engine(f"sqlite:///{(tmp_path / 'merge.db').as_posix()}")
        Base.metadata.create_all(engine)
        self.sm = session_factory()
        self.graph = GraphStore()
        self.graph.load(self.sm)

    def make_doc_with_chunks(self, n=2):
        db = self.sm()
        doc = Document(filename=f"doc{n}.md", title="t", content_hash=f"h{n}", content="c", source_type="scan")
        db.add(doc)
        db.flush()
        chunks = [
            Chunk(document_id=doc.id, chunk_index=i, chunk_type="section", content=f"c{i}")
            for i in range(n)
        ]
        db.add_all(chunks)
        db.commit()
        ids = [c.id for c in chunks]
        db.close()
        return ids


def _apply(harness, chunk_ids, entities, relations, fuzzy=True):
    db = harness.sm()
    chunks = db.query(Chunk).filter(Chunk.id.in_(chunk_ids)).all()
    ext = ExtractionResult(
        entities=[ExtractedEntity(**e) for e in entities],
        relations=[ExtractedRelation(**r) for r in relations],
    )
    stats = apply_extractions(db, chunks, [ext] * len(chunks), harness.graph, fuzzy=fuzzy)
    db.commit()
    db.close()
    # 生产流程：事务提交后全量重载内存图（下次归并基于最新别名表）
    harness.graph.rebuild(harness.sm)
    return stats


def test_merger_exact_alias_and_orphan_cleanup(tmp_path):
    h = _MergeHarness(tmp_path)
    ids = h.make_doc_with_chunks(2)

    # 第一次：华董汇 + Ame + 关系
    stats = _apply(h, ids, [
        {"name": "华董汇", "entity_type": "Community", "description": "d1", "aliases": ["华董汇圈子"]},
        {"name": "Ame", "entity_type": "Product", "description": "", "aliases": []},
    ], [
        {"source": "华董汇", "target": "Ame", "relation_type": "属于平台", "description": ""},
    ])
    assert stats.entities_created == 2
    assert stats.relations_created == 1

    # 第二次（另一 chunk）：同实体精确命中（含别名）→ 并入而非新建
    stats2 = _apply(h, ids[:1], [
        {"name": "华董汇圈子", "entity_type": "Community", "description": "更长的描述会胜出", "aliases": []},
    ], [])
    assert stats2.entities_created == 0
    assert stats2.entities_merged >= 1

    db = h.sm()
    entities = db.query(Entity).all()
    assert len(entities) == 2
    hd = next(e for e in entities if e.name == "华董汇")
    assert "更长的描述会胜出" == hd.description
    rel = db.query(Relation).one()
    assert rel.evidence_count >= 2
    db.close()

    # 删除文档 → 孤儿清理（级联关系）
    db = h.sm()
    doc = db.query(Document).one()
    db.delete(doc)
    db.flush()
    removed = refresh_mentions_and_cleanup(db)
    db.commit()
    assert removed == 2
    assert db.query(Entity).count() == 0
    assert db.query(Relation).count() == 0
    db.close()


def test_merger_fuzzy_merge_threshold(tmp_path):
    h = _MergeHarness(tmp_path)
    ids = h.make_doc_with_chunks(2)

    _apply(h, ids[:1], [{"name": "漫游社交", "entity_type": "Feature", "description": "", "aliases": []}], [])

    # 高相似（≥0.85）→ 模糊并入
    stats = _apply(h, ids[1:], [{"name": "漫游社交吧", "entity_type": "Feature", "description": "", "aliases": []}], [])
    assert stats.entities_created == 0

    # 低相似 → 新建
    stats2 = _apply(h, ids[1:], [{"name": "完全不同的功能名称", "entity_type": "Feature", "description": "", "aliases": []}], [])
    assert stats2.entities_created == 1
