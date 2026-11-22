"""CSRF defence on top of SameSite=Lax cookies: mutating requests must carry
X-Requested-With and, when the browser sends an Origin, it must be an allowed one."""

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from app.core.config import get_settings
from app.core.errors import problem

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


class CSRFMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        if request.method not in SAFE_METHODS and request.url.path.startswith("/api/"):
            if not request.headers.get("x-requested-with"):
                return problem(
                    403,
                    "csrf_header_missing",
                    "Forbidden",
                    "Mutating requests must include the X-Requested-With header.",
                    request.url.path,
                )
            origin = request.headers.get("origin")
            if origin and origin not in get_settings().allowed_origins:
                return problem(
                    403,
                    "csrf_origin_rejected",
                    "Forbidden",
                    "Request origin is not allowed.",
                    request.url.path,
                )
        return await call_next(request)
