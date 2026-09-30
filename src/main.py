import logging
import os
import time
import uuid

import redis.asyncio as redis_async
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from src.api.v1.routes import auth, batch, biometric, health, reports, storage, verify
from src.config.settings import settings
from src.core.logging import configure_logging

configure_logging()
logger = logging.getLogger(__name__)

app = FastAPI(
    title="Hotel Aadhaar Identity Verification Gateway",
    version=settings.APP_VERSION,
    description=(
        "Consent-based Aadhaar credential verification with optional authorised "
        "biometric authentication gateway integration."
    ),
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
)

origins = [o.strip() for o in settings.CORS_ORIGINS.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type", "X-API-Key", "X-Request-ID", "X-Admin-Key"],
)
app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=[h.strip() for h in settings.TRUSTED_HOSTS.split(",") if h.strip()],
)


@app.middleware("http")
async def request_context_and_rate_limit(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID", uuid.uuid4().hex)

    if request.url.path not in {"/health", "/health/ready"}:
        client_ip = request.client.host if request.client else "unknown"
        minute = int(time.time() // 60)
        key = f"rate:{client_ip}:{minute}"
        try:
            r = redis_async.from_url(settings.REDIS_URL, decode_responses=True)
            count = await r.incr(key)
            if count == 1:
                await r.expire(key, 90)
            await r.aclose()
            if count > settings.RATE_LIMIT_PER_MINUTE:
                response = JSONResponse(
                    status_code=429,
                    content={"detail": "Rate limit exceeded"},
                )
                response.headers["X-Request-ID"] = request_id
                return response
        except Exception:
            logger.warning("Rate-limit backend unavailable", exc_info=False)

    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store"
    return response


static_path = os.path.join(os.path.dirname(__file__), "static")
if os.path.isdir(static_path):
    app.mount("/static", StaticFiles(directory=static_path), name="static")

    @app.get("/dashboard", include_in_schema=False)
    async def get_dashboard():
        return FileResponse(os.path.join(static_path, "dashboard.html"))


prefix = settings.API_PREFIX
app.include_router(health.router, tags=["Health"])
app.include_router(auth.router, prefix=prefix, tags=["Auth"])
app.include_router(verify.router, prefix=prefix, tags=["Verification"])
app.include_router(biometric.router, prefix=prefix, tags=["Biometric"])
app.include_router(batch.router, prefix=prefix, tags=["Bulk"])
app.include_router(reports.router, prefix=prefix, tags=["Reports"])
app.include_router(storage.router, prefix=prefix, tags=["Storage"])
