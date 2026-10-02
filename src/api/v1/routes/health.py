import time

from fastapi import APIRouter, Request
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
async def health_ready(request: Request):
    checks = {}

    try:
        async with async_session_factory() as session:
            await session.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception:
        checks["database"] = "error"

    if settings.RUNTIME_MODE == "single":
        worker = getattr(request.app.state, 'local_worker', None)
        checks['worker'] = 'ok' if worker and not worker.done() else 'error'
    else:
        import redis.asyncio as redis_async
        try:
            async with redis_async.from_url(settings.REDIS_URL, socket_connect_timeout=2,
                                             socket_timeout=2) as r:
                await r.ping()
            checks["redis"] = "ok"
        except Exception:
            checks["redis"] = "error"

    try:
        checks["storage"] = "ok" if storage.readiness_probe() else "error"
    except Exception:
        checks["storage"] = "error"

    all_ok = all(v == "ok" for v in checks.values())
    payload = {
        "status": "ready" if all_ok else "degraded",
        "checks": checks,
        "timestamp": time.time(),
    }
    return JSONResponse(status_code=200 if all_ok else 503, content=payload)
