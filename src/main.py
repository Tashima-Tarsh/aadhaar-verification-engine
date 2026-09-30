from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.api.v1.routes import auth, batch, health, reports, verify
from src.config.settings import settings
from src.core.logging import configure_logging
from src.core.rate_limit import RedisRateLimitMiddleware

configure_logging()

production = settings.ENVIRONMENT.lower() == "production"
app = FastAPI(
    title="Hotel Aadhaar Identity Verification Gateway",
    version=settings.APP_VERSION,
    description=(
        "Consent-based UIDAI Paperless Offline e-KYC verification with an authorised "
        "AUA/Sub-AUA biometric authentication integration boundary."
    ),
    docs_url=None if production else "/api/docs",
    redoc_url=None if production else "/api/redoc",
    openapi_url=None if production else "/api/openapi.json",
)

app.add_middleware(RedisRateLimitMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type", "X-API-Key", "X-Request-ID"],
)

PREFIX = settings.API_PREFIX
app.include_router(health.router, tags=["Health"])
app.include_router(auth.router, prefix=PREFIX, tags=["Auth"])
app.include_router(verify.router, prefix=PREFIX, tags=["Verification"])
app.include_router(batch.router, prefix=PREFIX, tags=["Bulk"])
app.include_router(reports.router, prefix=PREFIX, tags=["Reports"])
