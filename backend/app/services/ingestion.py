"""摄取编排：文档 → 分块 → 向量化 → 抽取 → 归并入库 → 内存态刷新。

状态机：pending → parsing → chunking → embedding → extracting → merging
        → success | partial | failed
- 每步更新 job.step/steps_log（小事务提交，供前端轮询）
- 抽取单 chunk 失败重试后记入 failed_chunks 继续（job=partial）
- 归并在一个短事务内完成：删旧溯源 → 插新 → 归并 → 孤儿清理
- 事务提交后：GraphStore 全量重载 + VectorStore 差集更新
"""

import asyncio
import hashlib
from datetime import datetime, timezone

import numpy as np
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.logging import get_logger
from app.db.base import session_factory
from app.db.models import Chunk, Document, IngestionJob
from app.llm.client import BaseLLMClient, ExtractParseError, LLMError, get_llm
from app.services import merger
from app.services.chunker import doc_title_from_text, parse_markdown
from app.services.extractor import ExtractionResult, extract_chunk
from app.storage import runtime

logger = get_logger(__name__)

# 进程内运行中的任务注册表（观察/等待用；持久状态在 ingestion_jobs 表）
_running_jobs: dict[int, asyncio.Task] = {}


class DuplicateDocumentError(Exception):
    """重复文档（content_hash 已存在）。"""


# ============================================================
# 任务创建
# ============================================================
def create_document_with_job(
    db: Session,
    *,
    filename: str,
    content: str,
    source_type: str = "upload",
) -> tuple[Document, IngestionJob]:
    content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
    if db.query(Document).filter_by(content_hash=content_hash).one_or_none():
        raise DuplicateDocumentError(f"内容相同的文档已存在：{filename}")
    doc = Document(
        filename=filename,
        title=doc_title_from_text(content, filename),
        source_type=source_type,
        content_hash=content_hash,
        content=content,
        char_count=len(content),
        status="pending",
    )
    db.add(doc)
    db.flush()
    job = IngestionJob(document_id=doc.id, status="pending", steps_log=[])
    db.add(job)
    db.commit()
    return doc, job


def create_reingest_job(db: Session, document_id: int) -> IngestionJob:
    job = IngestionJob(document_id=document_id, status="pending", steps_log=[])
    db.add(job)
    db.commit()
    return job


def start_job(job_id: int) -> None:
    """异步启动摄取任务（不阻塞请求）。"""
    task = asyncio.create_task(_run_job(job_id))
    _running_jobs[job_id] = task

    def _pop(_t: asyncio.Task) -> None:
        _running_jobs.pop(job_id, None)

    task.add_done_callback(_pop)


async def wait_job(job_id: int, timeout: float = 300.0) -> None:
    """等待任务结束（测试/同步场景用）。"""
    task = _running_jobs.get(job_id)
    if task is not None:
        await asyncio.wait_for(asyncio.shield(task), timeout=timeout)


# ============================================================
# 状态机辅助
# ============================================================
def _log_step(db: Session, job: IngestionJob, step: str, status: str, detail: str = "") -> None:
    """更新当前步并追加日志（小事务，立即可见）。"""
    job.step = step
    job.steps_log = list(job.steps_log or []) + [
        {
            "step": step,
            "status": status,
            "detail": detail,
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
    ]
    db.add(job)
    db.commit()


# ============================================================
# 主流程
# ============================================================
async def _run_job(job_id: int) -> None:
    settings = get_settings()
    sm: sessionmaker = session_factory()
    db = sm()
    try:
        job = db.get(IngestionJob, job_id)
        if job is None:
            logger.error("任务 %d 不存在", job_id)
            return
        doc = db.get(Document, job.document_id)
        if doc is None:
            job.status = "failed"
            job.error = "文档不存在"
            db.add(job)
            db.commit()
            return

        job.status = "running"
        job.started_at = datetime.now(timezone.utc)
        job.failed_chunks = []
        db.add(job)
        db.commit()
        doc.status = "processing"
        db.add(doc)
        db.commit()

        try:
            await _execute(sm, db, job, doc, settings)
        except Exception as exc:
            logger.exception("任务 %d 失败", job_id)
            job.status = "failed"
            job.error = str(exc)[:500]
            job.finished_at = datetime.now(timezone.utc)
            db.add(job)
            doc.status = "failed"
            db.add(doc)
            db.commit()
    finally:
        db.close()


async def _execute(sm: sessionmaker, db: Session, job: IngestionJob, doc: Document, settings) -> None:
    llm: BaseLLMClient = get_llm()

    # ---- parsing / chunking ----
    _log_step(db, job, "parsing", "running")
    title = doc_title_from_text(doc.content or "", doc.filename)
    doc.title = title
    db.add(doc)
    db.commit()
    _log_step(db, job, "parsing", "ok", f"标题：{title}")

    _log_step(db, job, "chunking", "running")
    raw_chunks = parse_markdown(
        doc.content or "",
        doc_title=title,
        max_chars=settings.chunk_max_chars,
        overlap=settings.chunk_overlap_chars,
    )
    if not raw_chunks:
        raise ValueError("文档解析后没有可用分块（内容为空或格式不支持）")
    _log_step(db, job, "chunking", "ok", f"{len(raw_chunks)} 块")

    # ---- embedding（整批失败才重试）----
    _log_step(db, job, "embedding", "running")
    vectors = await _embed_with_retry(llm, [c.content for c in raw_chunks])
    _log_step(db, job, "embedding", "ok", f"{len(vectors)} 向量")

    # ---- extracting（单块失败记录后继续）----
    _log_step(db, job, "extracting", "running")
    extractions, failed = await _extract_all(
        llm, title, raw_chunks, concurrency=settings.llm_concurrency
    )
    detail = f"成功 {len(raw_chunks) - len(failed)} / {len(raw_chunks)}"
    if failed:
        _log_step(db, job, "extracting", "partial", detail)
    else:
        _log_step(db, job, "extracting", "ok", detail)

    # ---- merging（短事务）----
    _log_step(db, job, "merging", "running")
    merge_stats = _merge_in_transaction(
        sm, doc.id, raw_chunks, vectors, extractions, settings
    )
    _log_step(
        db, job, "merging", "ok",
        "新建实体 {0} / 并入 {1} / 关系 {2} / 孤儿清理 {3}".format(
            merge_stats.entities_created, merge_stats.entities_merged,
            merge_stats.relations_created, merge_stats.orphans_removed,
        ),
    )

    # ---- 收尾 ----
    job.failed_chunks = failed or None
    job.status = "partial" if failed else "success"
    job.finished_at = datetime.now(timezone.utc)
    db.add(job)
    # merging 事务里已把文档置为 active；此处兜底
    doc.status = "active"
    db.add(doc)
    db.commit()
    logger.info(
        "任务 %d 完成：%s（实体 +%d，关系 +%d）",
        job.id, job.status, merge_stats.entities_created, merge_stats.relations_created,
    )


async def _embed_with_retry(llm: BaseLLMClient, texts: list[str]) -> list[np.ndarray]:
    settings = get_settings()
    last_exc: Exception | None = None
    for attempt in range(max(settings.llm_max_retries, 1)):
        try:
            vectors = await llm.embed(texts)
            if len(vectors) != len(texts):
                raise LLMError(f"向量数量不符：{len(vectors)} / {len(texts)}")
            return vectors
        except Exception as exc:
            last_exc = exc
            logger.warning("embedding 第 %d 次失败：%s", attempt + 1, exc)
            await asyncio.sleep(2**attempt)
    raise LLMError(f"Embedding 重试耗尽：{last_exc}")


async def _extract_all(
    llm: BaseLLMClient,
    doc_title: str,
    raw_chunks,
    *,
    concurrency: int,
) -> tuple[list[ExtractionResult | None], list[dict]]:
    settings = get_settings()
    sem = asyncio.Semaphore(max(concurrency, 1))
    extractions: list[ExtractionResult | None] = [None] * len(raw_chunks)
    failed: list[dict] = []

    async def one(i: int) -> None:
        c = raw_chunks[i]
        async with sem:
            last_err = ""
            for attempt in range(max(settings.llm_max_retries, 1)):
                try:
                    extractions[i] = await extract_chunk(llm, doc_title, c.heading_path, c.content)
                    return
                except (ExtractParseError, LLMError) as exc:
                    last_err = str(exc)[:200]
                    await asyncio.sleep(2**attempt)
            failed.append({
                "chunk_index": i,
                "heading_path": c.heading_path,
                "error": last_err,
            })

    await asyncio.gather(*(one(i) for i in range(len(raw_chunks))))
    failed.sort(key=lambda f: f["chunk_index"])
    return extractions, failed


def _merge_in_transaction(
    sm: sessionmaker,
    document_id: int,
    raw_chunks,
    vectors: list[np.ndarray],
    extractions: list[ExtractionResult | None],
    settings,
) -> merger.MergeStats:
    graph_store = runtime.get_graph()
    vector_store = runtime.get_vector()

    db = sm()
    try:
        old_ids = [row[0] for row in db.query(Chunk.id).filter_by(document_id=document_id).all()]
        db.query(Chunk).filter_by(document_id=document_id).delete()
        db.flush()

        chunks: list[Chunk] = []
        for i, c in enumerate(raw_chunks):
            chunks.append(
                Chunk(
                    document_id=document_id,
                    chunk_index=i,
                    chunk_type=c.chunk_type,
                    heading_path=c.heading_path[:500],
                    content=c.content,
                    char_count=len(c.content),
                    embedding=vectors[i].tobytes(),
                    embedding_model=settings.llm_embedding_model,
                )
            )
        db.add_all(chunks)
        db.flush()

        stats = merger.apply_extractions(
            db, chunks, extractions, graph_store, fuzzy=settings.extract_entity_fuzzy_merge
        )
        stats.orphans_removed = merger.refresh_mentions_and_cleanup(db)
        db.query(Document).filter_by(id=document_id).update({"status": "active"})
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

    # 内存态刷新：SQLite 是唯一真相，图全量重载；向量差集更新
    graph_store.rebuild(sm)
    if old_ids:
        vector_store.remove(old_ids)
    for chunk, vec in zip(chunks, vectors, strict=False):
        vector_store.add(chunk.id, vec)
    return stats


# ============================================================
# 扫描与维护
# ============================================================
async def scan_seed_docs(wait: bool = False) -> tuple[int, int, list[int]]:
    """扫描 seed_docs_dir 下 *.md/*.txt，为新增内容建文档+任务。"""
    settings = get_settings()
    sm: sessionmaker = session_factory()
    db = sm()
    created, skipped, job_ids = 0, 0, []
    try:
        for path in sorted(settings.seed_docs_path.glob("*.md")) + sorted(
            settings.seed_docs_path.glob("*.txt")
        ):
            content = path.read_text(encoding="utf-8", errors="ignore")
            try:
                _doc, job = create_document_with_job(
                    db, filename=path.name, content=content, source_type="scan"
                )
            except DuplicateDocumentError:
                skipped += 1
                continue
            job_ids.append(job.id)
            created += 1
    finally:
        db.close()

    for jid in job_ids:
        start_job(jid)
    if wait and job_ids:
        await asyncio.gather(*(wait_job(jid) for jid in job_ids))
    return created, skipped, job_ids


def delete_document(db: Session, document_id: int) -> dict:
    """删除文档（级联 chunk/job），清理孤儿实体，刷新内存态。"""
    graph_store = runtime.get_graph()
    vector_store = runtime.get_vector()
    sm = session_factory()

    doc = db.get(Document, document_id)
    if doc is None:
        raise ValueError("文档不存在")
    chunk_ids = [row[0] for row in db.query(Chunk.id).filter_by(document_id=document_id).all()]
    db.delete(doc)  # ORM 级联 chunks / jobs / entity_chunks
    db.flush()
    removed = merger.refresh_mentions_and_cleanup(db)
    db.commit()

    graph_store.rebuild(sm())
    if chunk_ids:
        vector_store.remove(chunk_ids)
    return {"deleted": document_id, "chunk_ids": len(chunk_ids), "orphans_removed": removed}


def job_to_dict(job: IngestionJob, *, doc: Document | None = None) -> dict:
    data = {
        "id": job.id,
        "document_id": job.document_id,
        "status": job.status,
        "step": job.step,
        "steps_log": job.steps_log or [],
        "failed_chunks": job.failed_chunks,
        "error": job.error,
        "started_at": job.started_at.isoformat() if job.started_at else None,
        "finished_at": job.finished_at.isoformat() if job.finished_at else None,
        "created_at": job.created_at.isoformat() if job.created_at else None,
    }
    if doc is not None:
        data["document_title"] = doc.title
        data["document_filename"] = doc.filename
    return data
