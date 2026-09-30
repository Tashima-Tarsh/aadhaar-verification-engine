from typing import Optional

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    DATABASE_URL: str
    REDIS_URL: str
    CELERY_CONCURRENCY: int = 4

    STORAGE_ENDPOINT: str = "http://localhost:9000"
    STORAGE_ACCESS_KEY: str
    STORAGE_SECRET_KEY: str
    STORAGE_BUCKET: str = "aadhaar-platform"

    # UIDAI Paperless Offline e-KYC trust anchor. This must be the current
    # certificate published by UIDAI for offline e-KYC verification.
    UIDAI_OFFLINE_CERT_PATH: str = "certs/uidai_offline_publickey_2026.cer"

    ENCRYPTION_KEY: str
    JWT_SECRET: str
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 1
    PLATFORM_ADMIN_KEY: Optional[str] = None

    API_PREFIX: str = "/api/v1"
    APP_VERSION: str = "2.0.0"
    ENVIRONMENT: str = "development"
    RATE_LIMIT_PER_MINUTE: int = 60
    MAX_SINGLE_UPLOAD_MB: int = 25
    MAX_BULK_UPLOAD_MB: int = 250
    MAX_BULK_FILES: int = 100
    MAX_ZIP_ENTRIES: int = 10
    MAX_UNCOMPRESSED_XML_MB: int = 5

    DELETE_SOURCE_AFTER_PROCESSING: bool = True
    SOURCE_RETENTION_HOURS: int = 0

    WEBHOOK_RETRY_COUNT: int = 3
    REQUIRE_HTTPS_WEBHOOKS: bool = True
    WEBHOOK_ALLOWED_HOSTS: str = ""

    BIOMETRIC_AUTH_ENABLED: bool = False
    AUA_GATEWAY_URL: Optional[str] = None
    AUA_GATEWAY_API_KEY: Optional[str] = None
    AUA_REQUEST_TIMEOUT_SECONDS: float = 15.0

    CORS_ORIGINS: str = "http://localhost:3000"
    LOG_LEVEL: str = "INFO"
    SENTRY_DSN: Optional[str] = None

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @field_validator("JWT_SECRET")
    @classmethod
    def validate_jwt_secret(cls, value: str) -> str:
        if len(value) < 32:
            raise ValueError("JWT_SECRET must be at least 32 characters")
        return value

    @property
    def cors_origins(self) -> list[str]:
        return [v.strip() for v in self.CORS_ORIGINS.split(",") if v.strip()]

    @property
    def webhook_allowed_hosts(self) -> set[str]:
        return {v.strip().lower() for v in self.WEBHOOK_ALLOWED_HOSTS.split(",") if v.strip()}


settings = Settings()
