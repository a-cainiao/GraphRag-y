"""对话 API（P4 实现）。"""

from fastapi import APIRouter

router = APIRouter(prefix="/chat", tags=["chat"])
