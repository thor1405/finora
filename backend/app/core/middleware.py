"""Security middleware: response headers and request-shape enforcement."""

from __future__ import annotations

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

_UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}
_ALLOWED_CONTENT_TYPES = ("application/json", "multipart/form-data")
MAX_JSON_BODY = 1 * 1024 * 1024  # 1 MiB; uploads have their own limits


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        response = await call_next(request)
        h = response.headers
        h.setdefault("X-Content-Type-Options", "nosniff")
        h.setdefault("X-Frame-Options", "DENY")
        h.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        h.setdefault("Permissions-Policy", "camera=(self), microphone=(self), geolocation=()")
        h.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        if request.url.path.startswith("/api/") and not request.url.path.startswith("/api/docs"):
            # API responses carry personal financial data: never cache, never render.
            h.setdefault("Cache-Control", "no-store")
            h.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
        return response


class RequestShapeMiddleware(BaseHTTPMiddleware):
    """Reject state-changing requests that are not JSON/multipart.

    Browsers cannot send ``application/json`` cross-origin without a CORS
    preflight, so this (with SameSite cookies and the CSRF token) closes off
    classic form-based CSRF, including against the unauthenticated login route.
    """

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        if request.method in _UNSAFE and request.url.path.startswith("/api/"):
            length = request.headers.get("content-length")
            has_body = (length is not None and length != "0") or "transfer-encoding" in request.headers
            ctype = request.headers.get("content-type", "").split(";")[0].strip().lower()
            if has_body and ctype not in _ALLOWED_CONTENT_TYPES:
                return JSONResponse(
                    {"error": {"code": "unsupported_media_type", "message": "Send JSON (application/json)."}},
                    status_code=415,
                )
            if ctype == "application/json" and length and length.isdigit() and int(length) > MAX_JSON_BODY:
                return JSONResponse(
                    {"error": {"code": "payload_too_large", "message": "Request body is too large."}},
                    status_code=413,
                )
        return await call_next(request)
