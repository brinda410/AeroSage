from __future__ import annotations

import logging
import re
import threading
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

from app.api import auth, documents, health, research
from app.core.config import get_settings
from app.core.errors import AppError, app_error_handler, error_body
from app.core.logging import configure_logging, log, request_id_var
from app.core.ratelimit import client_ip, limiter
from app.core.session import CSRF_HEADER, UNSAFE_METHODS

logger = logging.getLogger("aerosage.api")
_RID = re.compile(r"[^A-Za-z0-9._-]")

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Permissions-Policy": "camera=(), geolocation=(), payment=()",
    "Cache-Control": "no-store",
}
API_CSP = "default-src 'none'; frame-ancestors 'none'"
# Same policy nginx sends, for when the API also serves the web app (single-service hosting).
WEB_CSP = ("default-src 'self'; script-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
           "font-src 'self' data:; frame-src blob:; connect-src 'self'; object-src 'none'; base-uri 'self'; "
           "form-action 'self'; frame-ancestors 'none'")


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Starts the ingestion worker inside the API process when AEROSAGE_EMBEDDED_WORKER is set."""
    stop = threading.Event()
    thread = None
    if get_settings().embedded_worker:
        from app.ingestion.worker import loop

        thread = threading.Thread(target=loop, args=(stop,), name="ingestion-worker", daemon=True)
        thread.start()
    yield
    stop.set()
    if thread:
        thread.join(timeout=10)


def mount_web(app: FastAPI, root: Path) -> None:
    """Serves the built frontend; unknown paths outside /api fall back to index.html for client routing."""
    root = root.resolve()
    index = root / "index.html"

    @app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    def web(path: str):
        if path.startswith("api/"):
            raise AppError(404, "not_found", "Not found.")
        target = (root / path).resolve()
        if path and target.is_file() and target.is_relative_to(root) and not any(p.startswith(".") for p in target.parts):
            headers = {"Cache-Control": "public, max-age=31536000, immutable"} if path.startswith("assets/") else {}
            return FileResponse(target, headers=headers)
        return FileResponse(index, headers={"Cache-Control": "no-cache"})


def _origin_allowed(request: Request, allowed: set[str]) -> bool:
    """Rejects state-changing requests that a browser sent from another site."""
    if request.headers.get("sec-fetch-site") == "cross-site":
        return False
    origin = request.headers.get("origin")
    if not origin:
        return True  # non-browser clients and same-origin navigations
    if origin in allowed:
        return True
    return urlsplit(origin).netloc == request.headers.get("host", "")


def create_app() -> FastAPI:
    settings = get_settings()
    settings.validate_for_runtime()
    configure_logging()
    for warning in settings.weak_settings():
        logger.warning("security setting: %s", warning)
    app = FastAPI(title="AEROSAGE API", version="0.1.0", debug=False, lifespan=lifespan,
                  docs_url="/api/docs" if settings.is_dev else None, redoc_url=None,
                  openapi_url="/api/openapi.json" if settings.is_dev else None)

    allowed_origins = set(settings.cors_origins)
    app.add_middleware(
        CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE"], allow_headers=["Authorization", "Content-Type", CSRF_HEADER],
        expose_headers=["X-Request-ID"], max_age=600,
    )

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        rid = _RID.sub("", request.headers.get("X-Request-ID", ""))[:64] or uuid.uuid4().hex[:16]
        token = request_id_var.set(rid)
        t0 = time.perf_counter()
        try:
            if request.method in UNSAFE_METHODS and not _origin_allowed(request, allowed_origins):
                log(logging.getLogger("aerosage.security"), "cross_site_blocked", level=logging.WARNING,
                    origin=request.headers.get("origin"), path=request.url.path)
                raise AppError(403, "cross_site_request", "Cross-site requests are not allowed.")
            if request.url.path.startswith("/api") and not request.url.path.startswith("/api/health"):
                limiter.check(f"ip:{client_ip(request)}", settings.requests_per_minute)
            response = await call_next(request)
        except AppError as e:
            response = JSONResponse(status_code=e.status, content=error_body(e.code, e.message))
        except Exception:
            logger.exception("unhandled error")
            response = JSONResponse(status_code=500, content=error_body("internal_error", "Unexpected server error."))
        is_api = request.url.path.startswith("/api")
        for k, v in SECURITY_HEADERS.items():
            if k == "Cache-Control" and not is_api:
                continue
            response.headers.setdefault(k, v)
        response.headers.setdefault("Content-Security-Policy", API_CSP if is_api else WEB_CSP)
        if settings.secure_cookies:
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        response.headers["X-Request-ID"] = rid
        log(logger, "request", method=request.method, path=request.url.path, status=response.status_code,
            ms=round((time.perf_counter() - t0) * 1000, 1))
        request_id_var.reset(token)
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_handler(_: Request, exc: RequestValidationError):
        first = exc.errors()[0] if exc.errors() else {}
        loc = ".".join(str(x) for x in first.get("loc", []) if x != "body")
        return JSONResponse(status_code=422, content=error_body("invalid_request", f"{loc}: {first.get('msg', '')}"))

    app.add_exception_handler(AppError, app_error_handler)
    for r in (health.router, auth.router, documents.router, research.router):
        app.include_router(r)
    if settings.static_dir and (settings.static_dir / "index.html").is_file():
        mount_web(app, settings.static_dir)
    return app


app = create_app()
