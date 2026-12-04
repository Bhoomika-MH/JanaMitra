"""Janamitra FastAPI application entrypoint."""
from __future__ import annotations

import asyncio
import contextlib
import time

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .config import settings
from .database import db
from .routers import admin, auth, complaints, field, incidents, intelligence, sla, tracking
from .security import rate_limiter
from .services.sla_service import evaluate_all_slas


@contextlib.asynccontextmanager
async def lifespan(_app: FastAPI):
    task: asyncio.Task[None] | None = None
    if settings.ENV != "test":
        async def _sla_loop() -> None:
            while True:
                try:
                    evaluate_all_slas()
                except Exception:
                    pass
                await asyncio.sleep(60)

        task = asyncio.create_task(_sla_loop())
    try:
        yield
    finally:
        if task:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="Janamitra — Your Voice. Our Responsibility. A Smarter City. AI-Powered Civic Operations & Collective Complaint Intelligence Platform",
    lifespan=lifespan,
)

app.state.metrics = {"requests": 0, "errors": 0, "total_latency_ms": 0.0, "avg_latency_ms": 0.0}


class SecurityAndMetricsMiddleware:
    """Pure ASGI middleware for rate limiting, security headers, and latency tracking."""

    def __init__(self, asgi_app: ASGIApp) -> None:
        self.asgi_app = asgi_app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.asgi_app(scope, receive, send)
            return

        start = time.perf_counter()
        request = Request(scope, receive=receive)
        try:
            remaining = rate_limiter.check(request)
        except HTTPException as exc:
            resp = JSONResponse(
                status_code=exc.status_code,
                content={"error": exc.detail, "status_code": exc.status_code, "path": scope.get("path", "")},
            )
            await resp(scope, receive, send)
            return

        status_code = 200

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                elapsed_ms = (time.perf_counter() - start) * 1000.0
                headers = list(message.get("headers", []))
                headers.append((b"x-process-time-ms", f"{elapsed_ms:.2f}".encode("ascii")))
                headers.append((b"x-ratelimit-remaining", str(remaining).encode("ascii")))
                headers.append((b"x-content-type-options", b"nosniff"))
                headers.append((b"x-frame-options", b"DENY"))
                headers.append((b"referrer-policy", b"strict-origin-when-cross-origin"))
                if request.headers.get("x-forwarded-proto", "").lower() == "https":
                    headers.append((b"strict-transport-security", b"max-age=31536000; includeSubDomains"))
                message["headers"] = headers
            await send(message)

        try:
            await self.asgi_app(scope, receive, send_wrapper)
        except Exception:
            app.state.metrics["errors"] += 1
            raise
        finally:
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            m = app.state.metrics
            m["requests"] += 1
            m["total_latency_ms"] += elapsed_ms
            m["avg_latency_ms"] = m["total_latency_ms"] / max(1, m["requests"])
            if status_code >= 500:
                m["errors"] += 1


app.add_middleware(SecurityAndMetricsMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": exc.detail, "status_code": exc.status_code, "path": request.url.path},
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    return JSONResponse(
        status_code=422,
        content={"error": "Input validation failed", "details": exc.errors(), "path": request.url.path},
    )


@app.get("/api/health")
def health():
    row = db.query_one("SELECT COUNT(*) AS cnt FROM complaints")
    return {
        "status": "ok",
        "service": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "db_engine": "postgres" if db.use_postgres else "sqlite",
        "complaints_count": int(row["cnt"]) if row else 0,
        "avg_latency_ms": round(app.state.metrics["avg_latency_ms"], 2),
    }


app.include_router(auth.router)
app.include_router(tracking.router)
app.include_router(sla.router)
app.include_router(field.router)
app.include_router(complaints.router)
app.include_router(incidents.router)
app.include_router(intelligence.router)
app.include_router(admin.router)
