import time

import redis.asyncio as redis_async
from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import text

from src.config.settings import settings
from src.core.database import async_session_factory
from src.utils.storage import storage

router = APIRouter()


@router.get("/health")
async def health_live():
    return {"status": "ok", "timestamp": time.time(), "version": settings.APP_VERSION}


@router.get("/health/ready")
async def health_ready():
    checks = {}

    try:
        async with async_session_factory() as session:
            await session.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception:
        checks["database"] = "error"

    try:
        r = redis_async.from_url(settings.REDIS_URL)
        await r.ping()
        await r.aclose()
        checks["redis"] = "ok"
    except Exception:
        checks["redis"] = "error"

    try:
        storage._get_client().head_bucket(Bucket=settings.STORAGE_BUCKET)
        checks["storage"] = "ok"
    except Exception:
        checks["storage"] = "error"

    all_ok = all(v == "ok" for v in checks.values())
    payload = {
        "status": "ready" if all_ok else "degraded",
        "checks": checks,
        "timestamp": time.time(),
    }
    return JSONResponse(status_code=200 if all_ok else 503, content=payload)
