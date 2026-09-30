import time

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import text

from src.config.settings import settings
from src.core.database import async_session_factory

router = APIRouter()


@router.get("/health")
async def health_live():
    return {"status": "ok", "timestamp": time.time(), "version": settings.APP_VERSION}


@router.get("/health/ready")
async def health_ready():
    checks: dict[str, str] = {}
    try:
        async with async_session_factory() as session:
            await session.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception:
        checks["database"] = "error"

    try:
        from redis.asyncio import Redis
        redis = Redis.from_url(settings.REDIS_URL)
        await redis.ping()
        await redis.aclose()
        checks["redis"] = "ok"
    except Exception:
        checks["redis"] = "error"

    try:
        from src.utils.storage import storage
        storage._get_client().head_bucket(Bucket=settings.STORAGE_BUCKET)
        checks["storage"] = "ok"
    except Exception:
        checks["storage"] = "error"

    ready = all(value == "ok" for value in checks.values())
    payload = {"status": "ready" if ready else "degraded", "checks": checks, "timestamp": time.time()}
    return JSONResponse(status_code=200 if ready else 503, content=payload)
