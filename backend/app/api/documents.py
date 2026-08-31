"""文档与摄取 API。"""

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.core.config import get_settings
from app.db.models import Chunk, Document, IngestionJob
from app.services import ingestion

router = APIRouter(prefix="/documents", tags=["documents"])

ALLOWED_SUFFIXES = {".md", ".txt"}


def _document_to_dict(doc: Document, latest_job: IngestionJob | None = None) -> dict:
    data = {
        "id": doc.id,
        "filename": doc.filename,
        "title": doc.title,
        "source_type": doc.source_type,
        "char_count": doc.char_count,
        "chunk_count": len(doc.chunks) if doc.chunks else None,
        "status": doc.status,
        "created_at": doc.created_at.isoformat(),
        "updated_at": doc.updated_at.isoformat(),
        "latest_job": ingestion.job_to_dict(latest_job, doc=doc) if latest_job else None,
    }
    return data


def _latest_job(db: Session, document_id: int) -> IngestionJob | None:
    return (
        db.query(IngestionJob)
        .filter_by(document_id=document_id)
        .order_by(IngestionJob.id.desc())
        .first()
    )


@router.get("")
async def list_documents(db: Session = Depends(get_db)) -> list[dict]:
    docs = db.query(Document).order_by(Document.id.desc()).all()
    return [_document_to_dict(d, _latest_job(db, d.id)) for d in docs]


@router.post("", status_code=201)
async def upload_document(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> dict:
    suffix = "." + (file.filename or "").rsplit(".", 1)[-1].lower() if "." in (file.filename or "") else ""
    if suffix not in ALLOWED_SUFFIXES:
        raise HTTPException(400, f"仅支持 {'/'.join(sorted(ALLOWED_SUFFIXES))} 文件")
    content = (await file.read()).decode("utf-8", errors="ignore")
    if not content.strip():
        raise HTTPException(400, "文件内容为空")

    settings = get_settings()
    try:
        doc, job = ingestion.create_document_with_job(
            db, filename=file.filename or "untitled.md", content=content, source_type="upload"
        )
    except ingestion.DuplicateDocumentError as exc:
        raise HTTPException(409, str(exc)) from exc

    # 留档上传原件
    try:
        target = settings.uploads_path / f"{doc.id}_{file.filename}"
        target.write_text(content, encoding="utf-8")
    except OSError:
        pass  # 留档失败不影响摄取

    ingestion.start_job(job.id)
    return {"id": doc.id, "job_id": job.id, "title": doc.title}


@router.post("/scan")
async def scan_docs() -> dict:
    created, skipped, job_ids = await ingestion.scan_seed_docs()
    return {"created": created, "skipped": skipped, "job_ids": job_ids}


@router.get("/{document_id}")
async def get_document(document_id: int, db: Session = Depends(get_db)) -> dict:
    doc = db.get(Document, document_id)
    if doc is None:
        raise HTTPException(404, "文档不存在")
    data = _document_to_dict(doc, _latest_job(db, document_id))
    data["content"] = doc.content
    return data


@router.get("/{document_id}/chunks")
async def get_document_chunks(
    document_id: int,
    db: Session = Depends(get_db),
    chunk_type: str | None = None,
) -> list[dict]:
    doc = db.get(Document, document_id)
    if doc is None:
        raise HTTPException(404, "文档不存在")
    q = db.query(Chunk).filter_by(document_id=document_id).order_by(Chunk.chunk_index)
    if chunk_type:
        q = q.filter(Chunk.chunk_type == chunk_type)
    return [
        {
            "id": c.id,
            "chunk_index": c.chunk_index,
            "chunk_type": c.chunk_type,
            "heading_path": c.heading_path,
            "content": c.content,
            "char_count": c.char_count,
            "pos_count": c.pos_count,
            "neg_count": c.neg_count,
            "weight": c.weight,
            "embedded": c.embedding is not None,
        }
        for c in q.all()
    ]


@router.post("/{document_id}/reingest")
async def reingest_document(document_id: int, db: Session = Depends(get_db)) -> dict:
    doc = db.get(Document, document_id)
    if doc is None:
        raise HTTPException(404, "文档不存在")
    job = ingestion.create_reingest_job(db, document_id)
    ingestion.start_job(job.id)
    return {"job_id": job.id}


@router.delete("/{document_id}")
async def delete_document(document_id: int, db: Session = Depends(get_db)) -> dict:
    try:
        result = ingestion.delete_document(db, document_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    return result
