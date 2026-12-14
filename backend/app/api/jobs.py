"""摄取任务列表、详情及失败重试。"""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, load_only

from app.api.deps import get_db
from app.db.models import Document, IngestionJob
from app.services import ingestion

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.get("")
async def list_jobs(
    db: Session = Depends(get_db),
    status: str | None = None,
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
    q: str | None = Query(default=None, max_length=255),
) -> dict:
    rows = db.query(IngestionJob, Document).join(Document).options(load_only(Document.title, Document.filename))
    if status:
        rows = rows.filter(IngestionJob.status == status)
    if q and q.strip():
        rows = rows.filter(Document.title.contains(q.strip(), autoescape=True)
                           | Document.filename.contains(q.strip(), autoescape=True))
    total = rows.count()
    rows = rows.order_by(IngestionJob.id.desc()).offset((page - 1) * size).limit(size)
    return {"items": [ingestion.job_to_dict(job, doc=doc) for job, doc in rows], "total": total}


@router.get("/{job_id}")
async def get_job(job_id: int, db: Session = Depends(get_db)) -> dict:
    job = db.get(IngestionJob, job_id)
    if job is None:
        raise HTTPException(404, "任务不存在")
    doc = db.get(Document, job.document_id, options=[load_only(Document.title, Document.filename)])
    return ingestion.job_to_dict(job, doc=doc)


@router.post("/{job_id}/retry")
async def retry_job(job_id: int, db: Session = Depends(get_db)) -> dict:
    old = db.get(IngestionJob, job_id)
    if old is None:
        raise HTTPException(404, "任务不存在")
    try:
        job = ingestion.create_reingest_job(db, old.document_id, retry=old)
    except ingestion.JobConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    ingestion.start_job(job.id)
    return {"job_id": job.id}
