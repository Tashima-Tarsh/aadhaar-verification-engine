from typing import Optional

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    DATABASE_URL: str
    REDIS_URL: str
    CELERY_CONCURRENCY: int = 4

    STORAGE_ENDPOINT: str = "http://localhost:9000"
    STORAGE_ACCESS_KEY: str
    STORAGE_SECRET_KEY: str
    STORAGE_BUCKET: str = "aadhaar-platform"

    UIDAI_PUBLIC_KEY_PATH: str = "certs/uidai_offline_publickey_2026.cer"
    UIDAI_OFFLINE_XML_CERT_PATH: str = "certs/uidai_offline_publickey_2026.cer"
    ENCRYPTION_KEY: str
    JWT_SECRET: str
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 1

    # Administrative tenant provisioning. Must be a strong random secret in production.
    PLATFORM_ADMIN_KEY: str

    API_PREFIX: str = "/api/v1"
    APP_VERSION: str = "2.0.0"
    RATE_LIMIT_PER_MINUTE: int = 60
    MAX_SINGLE_UPLOAD_MB: int = 20
    MAX_BULK_UPLOAD_MB: int = 250
    MAX_BULK_FILES: int = 100
    MAX_OFFLINE_XML_BYTES: int = 5 * 1024 * 1024
    MAX_ZIP_EXPANSION_RATIO: int = 25\n    DELETE_SOURCE_AFTER_PROCESSING: bool = True
    WEBHOOK_RETRY_COUNT: int = 3

    LIVENESS_ENABLED: bool = False\n    ALLOW_LEGACY_CUSTOM_QR: bool = False
    BIOMETRIC_PROVIDER: str = "disabled"\n    BIOMETRIC_PROVIDER_URL: Optional[str] = None\n    BIOMETRIC_PROVIDER_TOKEN: Optional[str] = None

    LOG_LEVEL: str = "INFO"
    SENTRY_DSN: Optional[str] = None
    CORS_ORIGINS: str = "http://localhost:3000"\n    TRUSTED_HOSTS: str = "localhost,127.0.0.1"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
