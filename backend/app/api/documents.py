"""文档列表、上传和摄取操作。"""

import asyncio
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session, defer

from app.api.deps import get_db
from app.core.config import get_settings
from app.core.logging import get_logger
from app.db.models import Chunk, Document, IngestionJob
from app.services import ingestion

router = APIRouter(prefix="/documents", tags=["documents"])
logger = get_logger(__name__)
ALLOWED_SUFFIXES = {".md", ".txt"}


def _document_to_dict(doc: Document, latest_job: IngestionJob | None, chunk_count: int) -> dict:
    return {
        "id": doc.id,
        "filename": doc.filename,
        "title": doc.title,
        "source_type": doc.source_type,
        "char_count": doc.char_count,
        "chunk_count": chunk_count,
        "status": doc.status,
        "created_at": doc.created_at.isoformat(),
        "updated_at": doc.updated_at.isoformat(),
        "latest_job": ingestion.job_to_dict(latest_job, doc=doc) if latest_job else None,
    }


def _documents(db: Session):
    # 由文档外键索引查计数和最新任务，列表不加载正文、片段及向量。
    latest_id = select(func.max(IngestionJob.id)).where(
        IngestionJob.document_id == Document.id
    ).correlate(Document).scalar_subquery()
    chunk_count = select(func.count(Chunk.id)).where(
        Chunk.document_id == Document.id
    ).correlate(Document).scalar_subquery()
    return db.query(Document, IngestionJob, chunk_count).outerjoin(IngestionJob, IngestionJob.id == latest_id)


@router.get("")
async def list_documents(
    db: Session = Depends(get_db),
    page: int | None = Query(default=None, ge=1),
    size: int = Query(default=20, ge=1, le=100),
    q: str | None = Query(default=None, max_length=255),
    status: str | None = None,
) -> list[dict] | dict:
    rows = _documents(db).options(defer(Document.content))
    if q and q.strip():
        rows = rows.filter(Document.title.contains(q.strip(), autoescape=True)
                           | Document.filename.contains(q.strip(), autoescape=True))
    if status:
        rows = rows.filter(IngestionJob.status == status)
    if page is not None:
        total = rows.with_entities(Document.id).count()
        rows = rows.order_by(Document.id.desc()).offset((page - 1) * size).limit(size)
        return {"items": [_document_to_dict(*row) for row in rows], "total": total}
    return [_document_to_dict(*row) for row in rows.order_by(Document.id.desc())]


@router.post("", status_code=201)
async def upload_document(file: UploadFile = File(...), db: Session = Depends(get_db)) -> dict:
    filename = file.filename or ""
    if len(filename) > 255 or "/" in filename or "\\" in filename or any(ord(ch) < 32 for ch in filename):
        raise HTTPException(400, "文件名无效")
    suffix = Path(filename).suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        raise HTTPException(400, "仅支持 .md 和 .txt 文件")
    settings = get_settings()
    limit = settings.upload_max_bytes
    if file.size is not None and file.size > limit:
        raise HTTPException(413, f"文件大小不能超过 {limit} 字节")
    raw = await file.read(limit + 1)
    if len(raw) > limit:
        raise HTTPException(413, f"文件大小不能超过 {limit} 字节")
    try:
        content = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(400, "请使用 UTF-8 编码的文本文件") from exc
    if not content.strip() or "\x00" in content:
        raise HTTPException(400, "文件为空或包含二进制内容")

    try:
        doc, job = ingestion.create_document_with_job(db, filename=filename, content=content)
    except ingestion.DuplicateDocumentError as exc:
        raise HTTPException(409, str(exc)) from exc

    ingestion.start_job(job.id)
    # 上传原名只用于展示，存档路径只使用服务端生成的标识和白名单后缀。
    target = settings.uploads_path / f"{doc.id}_{doc.content_hash}{suffix}"
    try:
        await asyncio.to_thread(target.write_bytes, raw)
    except OSError:
        logger.warning("文档 %d 上传留档失败", doc.id)
    return {"id": doc.id, "job_id": job.id, "title": doc.title}


@router.post("/scan")
async def scan_docs() -> dict:
    created, skipped, job_ids = await ingestion.scan_seed_docs()
    return {"created": created, "skipped": skipped, "job_ids": job_ids}


@router.get("/{document_id}")
async def get_document(document_id: int, db: Session = Depends(get_db)) -> dict:
    row = _documents(db).filter(Document.id == document_id).one_or_none()
    if row is None:
        raise HTTPException(404, "文档不存在")
    return {**_document_to_dict(*row), "content": row[0].content}


@router.get("/{document_id}/chunks")
async def get_document_chunks(
    document_id: int, db: Session = Depends(get_db), chunk_type: str | None = None,
) -> list[dict]:
    if not db.query(Document.id).filter_by(id=document_id).first():
        raise HTTPException(404, "文档不存在")
    query = db.query(
        Chunk.id, Chunk.chunk_index, Chunk.chunk_type, Chunk.heading_path, Chunk.content,
        Chunk.char_count, Chunk.pos_count, Chunk.neg_count, Chunk.weight,
        Chunk.embedding.is_not(None).label("embedded"),
    ).filter(Chunk.document_id == document_id).order_by(Chunk.chunk_index)
    if chunk_type:
        query = query.filter(Chunk.chunk_type == chunk_type)
    return [row._asdict() for row in query]


@router.post("/{document_id}/reingest")
async def reingest_document(document_id: int, db: Session = Depends(get_db)) -> dict:
    if not db.query(Document.id).filter_by(id=document_id).first():
        raise HTTPException(404, "文档不存在")
    job = ingestion.create_reingest_job(db, document_id)
    ingestion.start_job(job.id)
    return {"job_id": job.id}


@router.delete("/{document_id}")
async def delete_document(document_id: int, db: Session = Depends(get_db)) -> dict:
    try:
        return ingestion.delete_document(db, document_id)
    except ingestion.JobConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
