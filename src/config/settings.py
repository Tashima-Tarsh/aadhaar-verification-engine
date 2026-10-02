import os
from pathlib import Path
from typing import Literal, Optional

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    ENVIRONMENT: str = "development"
    RUNTIME_MODE: Literal["distributed", "single"] = "distributed"
    LOCAL_DATA_DIR: str = ".local-data"
    LOCAL_UI_DIR: str = "frontend/out"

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
    PLATFORM_ADMIN_KEY: str

    API_PREFIX: str = "/api/v1"
    APP_VERSION: str = "3.0.0"
    DOCS_ENABLED: bool = True
    RATE_LIMIT_PER_MINUTE: int = 60
    MAX_SINGLE_UPLOAD_MB: int = 20
    MAX_BULK_UPLOAD_MB: int = 250
    MAX_BULK_FILES: int = 100
    MAX_OFFLINE_XML_BYTES: int = 5 * 1024 * 1024
    MAX_ZIP_EXPANSION_RATIO: int = 25
    DELETE_SOURCE_AFTER_PROCESSING: bool = True
    WEBHOOK_RETRY_COUNT: int = 3

    LIVENESS_ENABLED: bool = False
    ALLOW_LEGACY_CUSTOM_QR: bool = False

    OVSE_ENABLED: bool = False
    OVSE_ORGANIZATION_NAME: Optional[str] = None
    OVSE_DOMAIN: Optional[str] = None
    OVSE_CALLBACK_URL: Optional[str] = None
    OVSE_PUBLIC_CERT_PATH: Optional[str] = None
    OVSE_APPLICATION_ID: Optional[str] = None
    OVSE_INTEGRATION_PATHWAY: str = "cross-device"

    BIOMETRIC_PROVIDER: str = "disabled"
    BIOMETRIC_PROVIDER_URL: Optional[str] = None
    BIOMETRIC_PROVIDER_TOKEN: Optional[str] = None
    BIOMETRIC_PROVIDER_TIMEOUT_SECONDS: float = 20.0
    BIOMETRIC_PROVIDER_CA_CERT: Optional[str] = None
    BIOMETRIC_PROVIDER_CLIENT_CERT: Optional[str] = None
    BIOMETRIC_PROVIDER_CLIENT_KEY: Optional[str] = None

    LOG_LEVEL: str = "INFO"
    SENTRY_DSN: Optional[str] = None
    CORS_ORIGINS: str = "http://localhost:3000"
    TRUSTED_HOSTS: str = "localhost,127.0.0.1"

    model_config = SettingsConfigDict(env_file=os.environ.get("AADHAAR_ENV_FILE", ".env"), extra="ignore")

    @model_validator(mode="after")
    def validate_production_configuration(self):
        if self.RUNTIME_MODE == "single":
            if not self.DATABASE_URL.startswith("sqlite+aiosqlite:///"):
                raise ValueError("Single-user mode requires a persistent SQLite database")
            if self.DATABASE_URL.endswith(":memory:"):
                raise ValueError("Single-user mode requires persistent storage")
            if self.ENVIRONMENT != "local":
                raise ValueError("Single-user mode is restricted to ENVIRONMENT=local")
            if self.ALLOW_LEGACY_CUSTOM_QR or self.LIVENESS_ENABLED:
                raise ValueError("Single-user mode supports signed Offline e-KYC ZIP/XML")
        if self.ENVIRONMENT.lower() not in {"production", "local"}:
            return self

        for name in ("JWT_SECRET", "ENCRYPTION_KEY", "PLATFORM_ADMIN_KEY"):
            value = getattr(self, name, "")
            if len(value) < 32 or "change_me" in value.lower():
                raise ValueError(f"{name} must be a strong production secret (minimum 32 characters)")

        if "*" in self.CORS_ORIGINS or "*" in self.TRUSTED_HOSTS:
            raise ValueError("Wildcard CORS or trusted hosts are forbidden in production")

        cert_path = Path(self.UIDAI_OFFLINE_XML_CERT_PATH)
        if not cert_path.exists():
            raise ValueError(
                f"UIDAI offline verification certificate not found: {cert_path}"
            )

        if self.BIOMETRIC_PROVIDER.lower() != "disabled":
            if not self.BIOMETRIC_PROVIDER_URL or not self.BIOMETRIC_PROVIDER_URL.startswith("https://"):
                raise ValueError("Enabled biometric provider requires an HTTPS endpoint")
            client_cert = bool(self.BIOMETRIC_PROVIDER_CLIENT_CERT)
            client_key = bool(self.BIOMETRIC_PROVIDER_CLIENT_KEY)
            if client_cert != client_key:
                raise ValueError("Biometric mTLS client certificate and key must be configured together")

        if self.OVSE_ENABLED:
            required = {
                "OVSE_ORGANIZATION_NAME": self.OVSE_ORGANIZATION_NAME,
                "OVSE_DOMAIN": self.OVSE_DOMAIN,
                "OVSE_CALLBACK_URL": self.OVSE_CALLBACK_URL,
                "OVSE_PUBLIC_CERT_PATH": self.OVSE_PUBLIC_CERT_PATH,
            }
            missing = [name for name, value in required.items() if not value]
            if missing:
                raise ValueError(f"OVSE enabled but configuration is incomplete: {', '.join(missing)}")
            if not str(self.OVSE_CALLBACK_URL).startswith("https://"):
                raise ValueError("OVSE callback URL must use HTTPS")
            if not Path(str(self.OVSE_PUBLIC_CERT_PATH)).exists():
                raise ValueError("OVSE public certificate file does not exist")

        return self


settings = Settings()
