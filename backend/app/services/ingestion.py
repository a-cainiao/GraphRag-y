"""持久化摄取任务，支持服务重启恢复及按失败片段重试。"""

import asyncio
import hashlib
from collections import defaultdict, deque
from datetime import datetime, timezone

import numpy as np
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, defer

from app.core.config import get_settings
from app.core.logging import get_logger
from app.db.base import session_factory
from app.db.models import Chunk, Document, IngestionJob
from app.llm.client import BaseLLMClient, ExtractParseError, LLMError, get_llm
from app.services import lexical, merger
from app.services.chunker import RawChunk, doc_title_from_text, parse_markdown
from app.services.extractor import ExtractionResult, extract_chunk
from app.storage import runtime

logger = get_logger(__name__)

_ACTIVE = ("pending", "running")
_running_jobs: dict[int, asyncio.Task] = {}
_job_slots: asyncio.Semaphore
_model_slots: asyncio.Semaphore


class DuplicateDocumentError(Exception):
    """重复文档（content_hash 已存在）。"""


class JobConflictError(Exception):
    """请求与文档当前任务状态冲突。"""


def create_document_with_job(
    db: Session, *, filename: str, content: str, source_type: str = "upload",
) -> tuple[Document, IngestionJob]:
    content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
    doc = Document(
        filename=filename, title=doc_title_from_text(content, filename), source_type=source_type,
        content_hash=content_hash, content=content, char_count=len(content), status="pending",
    )
    job = IngestionJob(document=doc, status="pending", steps_log=[])
    db.add(job)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if db.query(Document.id).filter_by(content_hash=content_hash).first():
            raise DuplicateDocumentError(f"内容相同的文档已存在：{filename}") from exc
        raise
    return doc, job


def create_reingest_job(db: Session, document_id: int, *, retry: IngestionJob | None = None) -> IngestionJob:
    latest = db.query(IngestionJob).filter_by(document_id=document_id).order_by(IngestionJob.id.desc()).first()
    if retry and retry.status not in ("partial", "failed"):
        raise JobConflictError("只能重试失败或部分成功的任务")
    if latest and latest.status in _ACTIVE:
        return latest
    if retry and (latest is None or latest.id != retry.id):
        raise JobConflictError("只可重试该文档最近一次失败或部分成功的任务")
    # 复制原始索引，让重启后的新任务仍能精确恢复到失败片段。
    job = IngestionJob(
        document_id=document_id, status="pending", steps_log=[],
        failed_chunks=retry.failed_chunks if retry else None,
    )
    db.add(job)
    db.commit()
    return job


def recover_jobs() -> int:
    """实例就绪后恢复未完任务。同一文档只允许最后一次申请生效。"""
    global _job_slots, _model_slots
    limit = max(get_settings().llm_concurrency, 1)
    _job_slots = asyncio.Semaphore(limit)
    _model_slots = asyncio.Semaphore(limit)
    with session_factory()() as db:
        active = db.query(IngestionJob).filter(
            IngestionJob.status.in_(_ACTIVE)
        ).order_by(IngestionJob.id.desc()).all()
        latest = dict(db.query(IngestionJob.document_id, func.max(IngestionJob.id)).filter(
            IngestionJob.document_id.in_({job.document_id for job in active})
        ).group_by(IngestionJob.document_id).all()) if active else {}
        queued = []
        for job in active:
            if latest[job.document_id] != job.id:
                job.status = "failed"
                job.error = "已由更新任务替代"
                job.finished_at = datetime.now(timezone.utc)
                continue
            job.status = "pending"
            job.step = ""
            job.started_at = None
            job.steps_log = []
            queued.append(job.id)
        db.commit()
    for job_id in reversed(queued):
        start_job(job_id)
    return len(queued)


async def shutdown_jobs() -> None:
    """未提交的工作保留 running 或 pending 状态，下次启动重试。"""
    tasks = list(_running_jobs.values())
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    _running_jobs.clear()


def start_job(job_id: int) -> None:
    if job_id in _running_jobs and not _running_jobs[job_id].done():
        return
    task = asyncio.create_task(_run_job(job_id), name=f"ingest-{job_id}")
    _running_jobs[job_id] = task

    def complete(done: asyncio.Task) -> None:
        if _running_jobs.get(job_id) is done:
            _running_jobs.pop(job_id)
        if not done.cancelled() and done.exception():
            logger.error("任务 %d 状态写入异常", job_id, exc_info=done.exception())

    task.add_done_callback(complete)


async def wait_job(job_id: int, timeout: float = 300.0) -> None:
    if task := _running_jobs.get(job_id):
        await asyncio.wait_for(asyncio.shield(task), timeout=timeout)


def _log_step(db: Session, job: IngestionJob, step: str, status: str, detail: str = "") -> None:
    job.step = step
    job.steps_log = [*(job.steps_log or []), {
        "step": step, "status": status, "detail": detail,
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }]
    db.commit()


async def _run_job(job_id: int) -> None:
    async with _job_slots:
        with session_factory()() as db:
            job = db.get(IngestionJob, job_id)
            if not job or job.status != "pending":
                return
            doc = db.get(Document, job.document_id)
            try:
                job.status = "running"
                job.started_at = datetime.now(timezone.utc)
                doc.status = "processing"
                db.commit()
                await _execute(db, job, doc)
            except Exception as exc:
                db.rollback()
                logger.exception("任务 %d 失败", job_id)
                # 归并和终态在同一事务内提交。失败时仍保留可用的上一版。
                if job.status in _ACTIVE:
                    job.status = "failed"
                    job.error = str(exc)[:500] if isinstance(exc, ValueError) else "知识处理失败，请检查配置后重试"
                    job.finished_at = datetime.now(timezone.utc)
                    has_chunks = db.query(Chunk.id).filter_by(document_id=doc.id).first()
                    doc.status = "active" if has_chunks else "failed"
                    _log_step(db, job, job.step, "failed", job.error)


async def _execute(db: Session, job: IngestionJob, doc: Document) -> None:
    llm = get_llm()
    settings = get_settings()
    title = doc_title_from_text(doc.content, doc.filename)
    vectors = None
    if job.failed_chunks:
        indices = sorted({item["chunk_index"] for item in job.failed_chunks})
        stored = db.query(Chunk).filter(
            Chunk.document_id == doc.id, Chunk.chunk_index.in_(indices)
        ).order_by(Chunk.chunk_index).all()
        if [c.chunk_index for c in stored] != indices:
            raise ValueError("原片段已变更，请重新摄取整份文档")
        if any(c.embedding_model != settings.llm_embedding_model or
               len(c.embedding or b"") != settings.llm_embedding_dim * 4 for c in stored):
            raise ValueError("向量模型已变化，请重新摄取整份文档")
        raw = [RawChunk(c.chunk_type, c.heading_path, c.content) for c in stored]
    else:
        _log_step(db, job, "parsing", "ok", f"标题：{title}")
        _log_step(db, job, "chunking", "running")
        raw = await asyncio.to_thread(
            parse_markdown, doc.content, doc_title=title, max_chars=settings.chunk_max_chars,
            overlap=settings.chunk_overlap_chars,
        )
        if not raw:
            raise ValueError("文档解析后没有可用分块")
        indices = list(range(len(raw)))
        _log_step(db, job, "chunking", "ok", f"{len(raw)} 块")
        _log_step(db, job, "embedding", "running")
        vectors = await _embed_with_retry(llm, [chunk.content for chunk in raw])
        _log_step(db, job, "embedding", "ok", f"{len(vectors)} 向量")

    _log_step(db, job, "extracting", "running", f"共 {len(raw)} 块")
    extractions, failed = await _extract_all(llm, title, raw, indices)
    detail = f"成功 {len(raw) - len(failed)} / {len(raw)}"
    _log_step(db, job, "extracting", "partial" if failed else "ok", detail)
    if failed and len(failed) == len(raw) and vectors is not None:
        raise ValueError("所有片段抽取失败，请检查模型配置后重试")

    _log_step(db, job, "merging", "running")
    if vectors is not None:
        stored, obsolete = _replace_chunks(db, doc.id, raw, vectors, bool(failed))
    # 失败且内容相同的片段继续使用上次的图谱证据。
    merger.detach_chunks(db, [c.id for c, ext in zip(stored, extractions, strict=True) if ext is not None])
    stats = merger.apply_extractions(
        db, stored, extractions, runtime.get_graph(), fuzzy=settings.extract_entity_fuzzy_merge
    )
    stats.orphans_removed = merger.refresh_mentions_and_cleanup(db)
    doc.status = "active"
    doc.title = title
    job.failed_chunks = failed or None
    job.status = "partial" if failed else "success"
    job.finished_at = datetime.now(timezone.utc)
    _log_step(db, job, "merging", "ok", (
        f"新建实体 {stats.entities_created} / 并入 {stats.entities_merged} / "
        f"新增关系 {stats.relations_created} / 清理实体 {stats.orphans_removed}"
    ))
    # 统一在提交后刷新，向量只替换本次摄取的文档。
    if vectors is not None:
        lexical.invalidate()
        runtime.get_vector().replace_many(
            obsolete, {c.id: vec for c, vec in zip(stored, vectors, strict=True)},
            embedding_model=settings.llm_embedding_model,
        )
    runtime.get_graph().rebuild(session_factory())


def _replace_chunks(
    db: Session, document_id: int, raw: list[RawChunk], vectors: list[np.ndarray], partial: bool,
) -> tuple[list[Chunk], list[int]]:
    """按片段内容复用原始 ID、反馈计数和手工权重。"""
    previous = defaultdict(deque)
    for chunk in db.query(Chunk).options(defer(Chunk.embedding)).filter_by(
        document_id=document_id
    ).order_by(Chunk.chunk_index):
        previous[chunk.content].append(chunk)

    stored = []
    for index, (item, vector) in enumerate(zip(raw, vectors, strict=True)):
        matches = previous[item.content]
        chunk = matches.popleft() if matches else Chunk(document_id=document_id, content=item.content)
        chunk.chunk_type = item.chunk_type
        chunk.chunk_index = index
        chunk.heading_path = item.heading_path[:500]
        chunk.char_count = len(item.content)
        chunk.embedding = vector.tobytes()
        chunk.embedding_model = get_settings().llm_embedding_model
        stored.append(chunk)
    obsolete = [chunk.id for group in previous.values() for chunk in group]
    if obsolete and partial:
        raise ValueError("分块方式已变化且抽取未完成，保留旧版，请重新摄取")
    db.add_all(stored)
    db.flush()
    if obsolete:
        merger.detach_chunks(db, obsolete)
        db.query(Chunk).filter(Chunk.id.in_(obsolete)).delete(synchronize_session=False)
    return stored, obsolete


async def _embed_with_retry(llm: BaseLLMClient, texts: list[str]) -> list[np.ndarray]:
    settings = get_settings()
    attempts = max(settings.llm_max_retries, 1)
    for attempt in range(attempts):
        try:
            async with _model_slots:
                vectors = await llm.embed(texts)
            if len(vectors) != len(texts):
                raise LLMError("向量数量不符")
            checked = [np.asarray(v, dtype=np.float32).reshape(-1) for v in vectors]
            if any(v.size != settings.llm_embedding_dim or not np.isfinite(v).all() for v in checked):
                raise ValueError("向量维度或数值异常，请检查向量模型配置")
            return checked
        except LLMError:
            if attempt + 1 == attempts:
                raise
            await asyncio.sleep(2**attempt)


async def _extract_all(
    llm: BaseLLMClient, title: str, raw: list[RawChunk], indices: list[int],
) -> tuple[list[ExtractionResult | None], list[dict]]:
    """使用固定数量的协程消费片段，所有文档共享同一个模型调用上限。"""
    settings = get_settings()
    attempts = max(settings.llm_max_retries, 1)
    extractions = [None] * len(raw)
    failed = []
    pending = iter(enumerate(raw))

    async def worker() -> None:
        for i, chunk in pending:
            for attempt in range(attempts):
                try:
                    async with _model_slots:
                        extractions[i] = await extract_chunk(llm, title, chunk.heading_path, chunk.content)
                    break
                except LLMError as exc:
                    # chat_json 对解析错误已经自行重试。
                    if isinstance(exc, ExtractParseError) or attempt + 1 == attempts:
                        failed.append({
                            "chunk_index": indices[i], "heading_path": chunk.heading_path,
                            "error": "模型返回格式异常" if isinstance(exc, ExtractParseError) else "模型调用失败",
                        })
                        break
                    await asyncio.sleep(2**attempt)

    async with asyncio.TaskGroup() as group:
        for _ in range(min(len(raw), max(settings.llm_concurrency, 1))):
            group.create_task(worker())
    failed.sort(key=lambda row: row["chunk_index"])
    return extractions, failed


async def scan_seed_docs(wait: bool = False) -> tuple[int, int, list[int]]:
    settings = get_settings()
    skipped, job_ids = 0, []
    if not settings.seed_docs_path.is_dir():
        return 0, 0, []
    with session_factory()() as db:
        for path in sorted(settings.seed_docs_path.iterdir()):
            if not path.is_file() or path.suffix.lower() not in (".md", ".txt"):
                continue
            try:
                if path.stat().st_size > settings.upload_max_bytes:
                    skipped += 1
                    continue
                content = path.read_text(encoding="utf-8-sig")
                if not content.strip() or "\x00" in content:
                    skipped += 1
                    continue
                _, job = create_document_with_job(db, filename=path.name, content=content, source_type="scan")
            except (DuplicateDocumentError, OSError, UnicodeError):
                skipped += 1
                continue
            job_ids.append(job.id)
            start_job(job.id)
    if wait and job_ids:
        await asyncio.gather(*(wait_job(jid) for jid in job_ids))
    return len(job_ids), skipped, job_ids


def delete_document(db: Session, document_id: int) -> dict:
    if not db.get(Document, document_id):
        raise ValueError("文档不存在")
    if db.query(IngestionJob.id).filter(
        IngestionJob.document_id == document_id, IngestionJob.status.in_(_ACTIVE)
    ).first():
        raise JobConflictError("文档正在处理，请等待任务结束后删除")
    chunk_ids = [cid for cid, in db.query(Chunk.id).filter_by(document_id=document_id)]
    merger.detach_chunks(db, chunk_ids)
    db.query(Document).filter_by(id=document_id).delete(synchronize_session=False)
    removed = merger.refresh_mentions_and_cleanup(db)
    db.commit()
    lexical.invalidate()
    runtime.get_graph().rebuild(session_factory())
    runtime.get_vector().remove(chunk_ids)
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
