"""文档与摄取任务 API（P3 实现）。"""

from fastapi import APIRouter

router = APIRouter(prefix="/documents", tags=["documents"])
