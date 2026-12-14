"""回归测试覆盖任务恢复、失败片段重试和可追溯的图谱更新。"""

import asyncio
import threading

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.db.base import session_factory
from app.db.models import Chunk, Entity, IngestionJob, Relation, RelationEvidence
from app.llm.client import ExtractParseError
from app.services import ingestion, merger
from app.services.extractor import ExtractedEntity, ExtractedRelation, ExtractionResult
from app.storage import runtime
from app.storage.vector_store import VectorStore
from conftest import wait_job


def _upload(client, text, filename="example.md"):
    response = client.post("/api/documents", files={"file": (filename, text.encode("utf-8"))})
    assert response.status_code == 201, response.text
    return response.json()


def test_vector_batch_replacement_validates_before_mutation():
    vectors = VectorStore(2, "new")
    a, b = np.eye(2, dtype=np.float32)
    vectors.replace_many([], {1: a, 2: b, 3: b}, embedding_model="new")
    with pytest.raises(ValueError):
        vectors.replace_many([3], {1: b, 2: np.array([np.nan, 1])}, embedding_model="new")
    assert vectors.count == 3 and vectors.search(a, 1)[0]["chunk_id"] == 1
    vectors.replace_many([1], {2: a, 4: b}, embedding_model="new")
    hits = vectors.search(a, 5)
    assert hits[0]["chunk_id"] == 2 and {h["chunk_id"] for h in hits} == {2, 3, 4}
    vectors.replace_many([], {3: a, 4: b}, embedding_model="old")
    assert vectors.count == 1 and vectors.search(a, 1)[0]["chunk_id"] == 2


def test_upload_validation_and_paged_lists(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "upload_max_bytes", 64)
    for name, content, status in [
        ("../test.md", b"text", 400), ("a.md", b"\x80", 400), ("b.txt", b"abc\x00", 400),
        ("a.txt", b"x" * 65, 413),
    ]:
        result = client.post("/api/documents", files={"file": (name, content)})
        assert result.status_code == status
    for name in ("handbook", "guide"):
        job = _upload(client, f"# {name}\nAme 漫游", filename=f"{name}.md")
        assert wait_job(client, job["job_id"])["status"] == "success"
    params = {"page": 1, "size": 1, "q": "guide", "status": "success"}
    docs = client.get("/api/documents", params=params).json()
    assert docs["total"] == 1 and docs["items"][0]["chunk_count"] == 1
    assert len(client.get("/api/documents").json()) == 2
    jobs = client.get("/api/jobs", params=params).json()
    assert jobs["total"] == 1 and jobs["items"][0]["document_title"] == "guide"
    assert client.get("/api/jobs?size=101").status_code == 422
    assert client.post(f"/api/jobs/{job['job_id']}/retry").status_code == 409


def test_partial_job_retries_only_failed_content(client, monkeypatch):
    calls = []
    original = ingestion.extract_chunk

    async def fail_once(llm, title, heading, content):
        calls.append(content)
        if content.startswith("二") and calls.count(content) == 1:
            raise ExtractParseError("malformed")
        return await original(llm, title, heading, content)

    monkeypatch.setattr(ingestion, "extract_chunk", fail_once)
    doc = _upload(client, "# 标题\n一 Ame 分身\n## 第二节\n二 Ame 漫游")
    job = wait_job(client, doc["job_id"])
    assert job["status"] == "partial" and job["failed_chunks"][0]["chunk_index"] == 1
    ids = [item["id"] for item in client.get(f"/api/documents/{doc['id']}/chunks").json()]
    retry = client.post(f"/api/jobs/{job['id']}/retry").json()
    done = wait_job(client, retry["job_id"])
    assert done["status"] == "success"
    assert "embedding" not in [entry["step"] for entry in done["steps_log"]]
    assert len(calls) == 3 and calls[-1].startswith("二")
    assert ids == [item["id"] for item in client.get(f"/api/documents/{doc['id']}/chunks").json()]
    assert client.post(f"/api/jobs/{job['id']}/retry").status_code == 409


def test_failed_rebuild_rolls_back_old_data(client, monkeypatch):
    doc = _upload(client, "# 介绍\nAme 漫游")
    assert wait_job(client, doc["job_id"])["status"] == "success"
    with session_factory()() as db:
        db.query(Chunk).one().weight = 0.5
        db.commit()
    original = client.get(f"/api/documents/{doc['id']}/chunks").json()

    def fail(*args, **kwargs):
        raise RuntimeError("模拟图谱归并失败")

    with monkeypatch.context() as patch:
        patch.setattr(merger, "apply_extractions", fail)
        retry = client.post(f"/api/documents/{doc['id']}/reingest").json()
        assert wait_job(client, retry["job_id"])["status"] == "failed"
    assert client.get(f"/api/documents/{doc['id']}").json()["status"] == "active"
    assert original == client.get(f"/api/documents/{doc['id']}/chunks").json()
    with session_factory()() as db:
        assert db.query(RelationEvidence).count() == 1
    retry = client.post(f"/api/jobs/{retry['job_id']}/retry").json()
    assert wait_job(client, retry["job_id"])["status"] == "success"
    assert original == client.get(f"/api/documents/{doc['id']}/chunks").json()


def test_duplicate_start_and_delete_during_ingestion(client, monkeypatch):
    signal = threading.Event()
    original = ingestion.extract_chunk

    async def pause(*args):
        while not signal.is_set():
            await asyncio.sleep(0.01)
        return await original(*args)

    monkeypatch.setattr(ingestion, "extract_chunk", pause)
    doc = _upload(client, "Ame 漫游")
    try:
        again = client.post(f"/api/documents/{doc['id']}/reingest").json()
        assert again["job_id"] == doc["job_id"]
        assert client.delete(f"/api/documents/{doc['id']}").status_code == 409
    finally:
        signal.set()
    assert wait_job(client, doc["job_id"])["status"] == "success"


def test_recover_pending_and_interrupted_jobs(app_env):
    from app.main import create_app

    with TestClient(create_app()):
        with session_factory()() as db:
            doc, old = ingestion.create_document_with_job(db, filename="a.md", content="Ame 漫游")
            old.status = "running"
            doc.status = "processing"
            latest = IngestionJob(document_id=doc.id, status="pending")
            db.add(latest)
            db.commit()
            _, interrupted = ingestion.create_document_with_job(db, filename="b.md", content="Ame 分身")
            interrupted.status = "running"
            db.commit()

    with TestClient(create_app()) as restarted:
        assert wait_job(restarted, old.id)["status"] == "failed"
        assert wait_job(restarted, latest.id)["status"] == "success"
        assert wait_job(restarted, interrupted.id)["status"] == "success"
        assert all(d["status"] == "active" for d in restarted.get("/api/documents").json())


def test_shared_extraction_limit_across_documents(app_env, monkeypatch):
    from app.main import create_app

    monkeypatch.setattr(get_settings(), "llm_concurrency", 2)
    active = peak = 0
    original = ingestion.extract_chunk

    async def delayed(*args):
        nonlocal active, peak
        active += 1
        peak = max(active, peak)
        try:
            await asyncio.sleep(0.08)
            return await original(*args)
        finally:
            active -= 1

    monkeypatch.setattr(ingestion, "extract_chunk", delayed)
    with TestClient(create_app()) as client:
        docs = [_upload(client, f"# 文档 {n}\nAme 漫游\n## 问答\nAme 分身") for n in range(3)]
        assert all(wait_job(client, d["job_id"])["status"] == "success" for d in docs)
    assert peak == 2


def test_rebuild_old_relations_without_evidence(client):
    doc = _upload(client, "Ame 漫游")
    assert wait_job(client, doc["job_id"])["status"] == "success"
    with session_factory()() as db:
        # 旧表只存计数，新表在数据库迁移完成时为空。
        db.query(RelationEvidence).delete()
        db.query(Relation).one().evidence_count = 12
        db.commit()
    reingest = client.post(f"/api/documents/{doc['id']}/reingest").json()
    assert wait_job(client, reingest["job_id"])["status"] == "success"
    with session_factory()() as db:
        assert db.query(Relation).one().evidence_count == 1
        assert db.query(RelationEvidence).count() == 1


def test_evidence_rebuild_and_delete(client):
    first = _upload(client, "# 第一份\nAme 漫游")
    second = _upload(client, "# 第二份\nAme 漫游")
    separate = _upload(client, "# 保留两端\nAme\n## 章节\n漫游")
    for doc in [first, second, separate]:
        assert wait_job(client, doc["job_id"])["status"] == "success"
    reingest = client.post(f"/api/documents/{first['id']}/reingest").json()
    assert wait_job(client, reingest["job_id"])["status"] == "success"
    graph = client.get("/api/graph?depth=2").json()
    assert len(graph["edges"]) == 1
    assert graph["edges"][0]["evidence_count"] == 2
    assert not client.get("/api/graph?limit=1").json()["edges"]
    assert not client.get("/api/graph?q=不存在的实体").json()["nodes"]
    eid = graph["nodes"][0]["id"]
    neighbor = client.get(f"/api/graph/entities/{eid}").json()["neighbors"][0]
    assert {entry["document_id"] for entry in neighbor["evidence"]} == {first["id"], second["id"]}
    assert client.delete(f"/api/documents/{first['id']}").status_code == 200
    assert client.get("/api/graph").json()["edges"][0]["evidence_count"] == 1
    assert client.delete(f"/api/documents/{second['id']}").status_code == 200
    graph = client.get("/api/graph").json()
    assert len(graph["nodes"]) == 2 and graph["edges"] == []


def test_merge_deduplicates_shared_sources_and_discards_self_loops(client):
    doc = _upload(client, "自定义文档")
    assert wait_job(client, doc["job_id"])["status"] == "success"
    graph = runtime.get_graph()
    with session_factory()() as db:
        ext = ExtractionResult(
            entities=[ExtractedEntity("平台", "Product"), ExtractedEntity("平台", "Page"),
                      ExtractedEntity("功能一", "Feature"), ExtractedEntity("功能二", "Feature"),
                      ExtractedEntity("产品", "Product")],
            relations=[ExtractedRelation("功能一", "产品", "属于"),
                       ExtractedRelation("功能二", "产品", "属于"),
                       ExtractedRelation("功能一", "功能二", "近似"),
                       ExtractedRelation("功能一", "平台", "歧义")],
        )
        merger.apply_extractions(db, [db.query(Chunk).one()], [ext], graph)
        merger.refresh_mentions_and_cleanup(db)
        db.commit()
        assert db.query(Entity).filter_by(name="平台").count() == 2
        assert db.query(Relation).count() == 3
        graph.rebuild(session_factory())
        assert len(graph.resolve_all("平台")) == 2
        merger.merge_entities_manually(db, graph.resolve("功能一"), graph.resolve("功能二"))
        assert db.query(Relation).one().evidence_count == 1
        assert db.query(RelationEvidence).count() == 1
