"""通用依赖：会话与管理员校验。"""

from fastapi import Header, HTTPException

from app.core.config import get_settings
from app.db.base import get_db


async def require_admin(
    x_admin_password: str | None = Header(default=None, alias="X-Admin-Password"),
) -> None:
    """管理接口校验；ADMIN_PASSWORD 为空 = 开发模式放行。"""
    expected = get_settings().admin_password
    if not expected:
        return
    if x_admin_password != expected:
        raise HTTPException(status_code=401, detail="管理密码错误")


__all__ = ["get_db", "require_admin"]
