"""用户反馈 API（P5 实现）。"""

from fastapi import APIRouter

router = APIRouter(prefix="/feedback", tags=["feedback"])
