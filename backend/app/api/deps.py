"""Anonymous browser isolation and short-lived, revocable administrator sessions."""
from hashlib import sha256
import secrets
from time import monotonic

from fastapi import HTTPException, Request, Response

from app.db.base import get_db
from app.db.models import Conversation

ADMIN_COOKIE = "ame_admin"
VISITOR_COOKIE = "ame_visitor"


def digest(token: str) -> str:
    return sha256(token.encode()).hexdigest()


def visitor(request: Request, response: Response) -> str:
    token = request.cookies.get(VISITOR_COOKIE)
    if not token or len(token) != 43:
        token = secrets.token_urlsafe(32)
        response.set_cookie(VISITOR_COOKIE, token, max_age=365 * 86400, httponly=True,
                            secure=request.app.state.settings.cookie_secure, samesite="lax", path="/api")
    return digest(token)


def owned_conversation(db, conversation_id: int, owner: str) -> Conversation:
    conv = db.query(Conversation).filter_by(id=conversation_id, owner_hash=owner).one_or_none()
    if conv is None:
        raise HTTPException(404, "会话不存在")
    return conv


def is_admin(request: Request) -> bool:
    state = request.app.state
    if state.settings.app_debug and not state.settings.admin_password.strip():
        return True
    key = digest(request.cookies.get(ADMIN_COOKIE, ""))
    return state.sessions.get(key, 0) > monotonic()


def require_admin(request: Request) -> None:
    if not is_admin(request):
        raise HTTPException(401, "登录已过期，请重新登录")


__all__ = ["get_db", "require_admin", "visitor", "owned_conversation"]
