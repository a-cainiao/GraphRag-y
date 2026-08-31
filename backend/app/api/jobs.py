"""摄取任务状态查询（前端 2s 轮询）。"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.db.models import Document, IngestionJob
from app.services.ingestion import job_to_dict

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.get("/{job_id}")
async def get_job(job_id: int, db: Session = Depends(get_db)) -> dict:
    job = db.get(IngestionJob, job_id)
    if job is None:
        raise HTTPException(404, "任务不存在")
    doc = db.get(Document, job.document_id)
    return job_to_dict(job, doc=doc)
