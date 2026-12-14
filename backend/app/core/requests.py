"""Pure ASGI middleware. Do not buffer or consume the SSE iterator."""
import json
from time import perf_counter
from uuid import uuid4

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse

from app.core.logging import get_logger

logger = get_logger(__name__)


class RequestLog:
    def __init__(self, app, origins):
        self.app, self.origins = app, origins

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        start = perf_counter()
        request_id = uuid4().hex
        status = 500
        headers = Headers(scope=scope)
        origin = headers.get("origin")
        method = scope["method"]

        async def send_with_id(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                outgoing = MutableHeaders(scope=message)
                outgoing["X-Request-ID"] = request_id
                outgoing["Cache-Control"] = "no-store"
                outgoing["X-Content-Type-Options"] = "nosniff"
            await send(message)

        try:
            if method not in ("GET", "HEAD", "OPTIONS") and origin:
                host = headers.get("host")
                if origin not in self.origins and origin not in (f"https://{host}", f"http://{host}"):
                    return await JSONResponse({"detail": "请求来源不受信任"}, status_code=403)(
                        scope, receive, send_with_id)
            await self.app(scope, receive, send_with_id)
        finally:
            logger.info(json.dumps({"request_id": request_id, "method": method,
                                    "route": getattr(scope.get("route"), "path", "unknown"),
                                    "status": status, "duration_ms": round((perf_counter() - start) * 1000, 1)}))
