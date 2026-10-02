import logging
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

from src.api.v1.routes import auth, batch, biometric, health, reports, verify
from src.config.settings import settings
from src.core.logging import configure_logging

configure_logging()
logger = logging.getLogger(__name__)

docs_url = "/api/docs" if settings.DOCS_ENABLED else None
redoc_url = "/api/redoc" if settings.DOCS_ENABLED else None
openapi_url = "/api/openapi.json" if settings.DOCS_ENABLED else None

lifespan = None
if settings.RUNTIME_MODE == "single":
    from src.services.local_runtime import local_lifespan
    lifespan = local_lifespan

_local_rate_counts = {}

app = FastAPI(
    lifespan=lifespan,
    title="Aadhaar Identity Verification & Trust Gateway",
    version=settings.APP_VERSION,
    description=(
        "Consent-based Aadhaar credential verification with a fail-closed boundary "
        "for authorised identity authentication providers."
    ),
    docs_url=docs_url,
    redoc_url=redoc_url,
    openapi_url=openapi_url,
)

REQUESTS = Counter(
    "identity_gateway_http_requests_total",
    "HTTP requests handled by the identity gateway",
    ["method", "route", "status"],
)
LATENCY = Histogram(
    "identity_gateway_http_request_duration_seconds",
    "HTTP request latency",
    ["method", "route"],
)

origins = [o.strip() for o in settings.CORS_ORIGINS.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=[
        "Authorization",
        "Content-Type",
        "X-API-Key",
        "X-Request-ID",
        "X-Admin-Key",
        "X-CSRF-Token",
    ],
)
app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=[h.strip() for h in settings.TRUSTED_HOSTS.split(",") if h.strip()],
)


@app.middleware("http")
async def request_context_rate_limit_and_metrics(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID", uuid.uuid4().hex)
    started = time.perf_counter()

    if request.url.path not in {"/health", "/health/ready", "/internal/metrics"}:
        client_ip = request.client.host if request.client else "unknown"
        minute = int(time.time() // 60)
        key = f"rate:{client_ip}:{minute}"
        try:
            if settings.RUNTIME_MODE == "single":
                for old_key in list(_local_rate_counts):
                    if not old_key.endswith(f":{minute}"):
                        del _local_rate_counts[old_key]
                count = _local_rate_counts[key] = _local_rate_counts.get(key, 0) + 1
            else:
                import redis.asyncio as redis_async
                async with redis_async.from_url(settings.REDIS_URL, decode_responses=True,
                                                 socket_connect_timeout=2, socket_timeout=2) as r:
                    pipe = r.pipeline()
                    pipe.incr(key)
                    pipe.expire(key, 90)
                    count, _ = await pipe.execute()
            if count > settings.RATE_LIMIT_PER_MINUTE:
                return JSONResponse(status_code=429, content={"detail": "Rate limit exceeded"},
                                    headers={"X-Request-ID": request_id, "Retry-After": "60"})
        except Exception:
            logger.warning("Rate-limit backend unavailable")
            return JSONResponse(status_code=503, content={"detail": "Request protection unavailable"})

    response = await call_next(request)

    route = request.scope.get("route")
    route_name = getattr(route, "path", "unmatched")
    elapsed = time.perf_counter() - started
    REQUESTS.labels(request.method, route_name, str(response.status_code)).inc()
    LATENCY.labels(request.method, route_name).observe(elapsed)

    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Cache-Control"] = "no-store"
    if settings.ENVIRONMENT.lower() == "production":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


@app.get("/internal/metrics", include_in_schema=False)
async def metrics():
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


prefix = settings.API_PREFIX
app.include_router(health.router, tags=["Health"])
app.include_router(auth.router, prefix=prefix, tags=["Auth"])
app.include_router(verify.router, prefix=prefix, tags=["Verification"])
app.include_router(biometric.router, prefix=prefix, tags=["Biometric"])
app.include_router(batch.router, prefix=prefix, tags=["Bulk"])
app.include_router(reports.router, prefix=prefix, tags=["Reports"])


if settings.RUNTIME_MODE == "single":
    from fastapi.staticfiles import StaticFiles
    app.mount("/", StaticFiles(directory=settings.LOCAL_UI_DIR, html=True), name="local-ui")
