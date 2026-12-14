"""Administrator login. The session registry follows the single-worker lifecycle."""
import secrets
from time import monotonic

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app.api.deps import ADMIN_COOKIE, digest, is_admin

router = APIRouter(prefix="/admin", tags=["session"])


class Login(BaseModel):
    password: str = Field(max_length=1024)


@router.get("/session")
async def session(request: Request) -> dict:
    return {"authenticated": is_admin(request), "dev_mode": not request.app.state.settings.admin_password.strip()}


@router.post("/login")
async def login(data: Login, request: Request, response: Response) -> dict:
    state = request.app.state
    settings = state.settings
    if settings.app_debug and not settings.admin_password.strip():
        return {"ok": True, "dev_mode": True}
    now = monotonic()
    ip = request.client.host if request.client else "local"
    failures = state.login_failures
    for key in list(failures):
        if failures[key][1] <= now:
            del failures[key]
    count, until = failures.get(ip, (0, now + 60))
    if count >= 8:
        raise HTTPException(429, "登录尝试过多，请稍后重试")
    if not secrets.compare_digest(data.password.encode(), settings.admin_password.encode()):
        failures[ip] = (count + 1, until)
        raise HTTPException(401, "密码错误")
    failures.pop(ip, None)
    sessions = state.sessions
    sessions.pop(digest(request.cookies.get(ADMIN_COOKIE, "")), None)
    for key in list(sessions):
        if sessions[key] <= now:
            del sessions[key]
    token = secrets.token_urlsafe(32)
    ttl = settings.admin_session_hours * 3600
    sessions[digest(token)] = now + ttl
    response.set_cookie(ADMIN_COOKIE, token, httponly=True, secure=settings.cookie_secure,
                        max_age=ttl, samesite="strict", path="/api")
    return {"ok": True, "dev_mode": False}


@router.post("/logout")
async def logout(request: Request, response: Response) -> dict:
    request.app.state.sessions.pop(digest(request.cookies.get(ADMIN_COOKIE, "")), None)
    response.delete_cookie(ADMIN_COOKIE, path="/api", httponly=True, samesite="strict")
    return {"ok": True}
