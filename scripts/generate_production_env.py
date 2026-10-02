#!/usr/bin/env python3
import argparse
import secrets
from pathlib import Path


def token(n=48):
    return secrets.token_urlsafe(n)


def main():
    parser = argparse.ArgumentParser(description="Generate a production .env file")
    parser.add_argument("--domain", required=True, help="Public HTTPS domain")
    parser.add_argument("--email", default="security@example.com", help="ACME contact email")
    parser.add_argument("--output", default=".env.production")
    args = parser.parse_args()

    postgres_password = token(32)
    redis_password = token(32)
    minio_root_password = token(32)
    storage_secret = token(32)

    values = {
        "ENVIRONMENT": "production",
        "DOMAIN": args.domain,
        "ACME_EMAIL": args.email,
        "POSTGRES_USER": "aadhaar_app",
        "POSTGRES_PASSWORD": postgres_password,
        "REDIS_PASSWORD": redis_password,
        "MINIO_ROOT_USER": "minio_root",
        "MINIO_ROOT_PASSWORD": minio_root_password,
        "STORAGE_ACCESS_KEY": "aadhaar_app_storage",
        "STORAGE_SECRET_KEY": storage_secret,
        "STORAGE_BUCKET": "aadhaar-platform",
        "DATABASE_URL": f"postgresql+asyncpg://aadhaar_app:{postgres_password}@db:5432/aadhaar_platform",
        "REDIS_URL": f"redis://:{redis_password}@redis:6379/0",
        "STORAGE_ENDPOINT": "http://minio:9000",
        "UIDAI_PUBLIC_KEY_PATH": "certs/uidai_offline_publickey_2026.cer",
        "UIDAI_OFFLINE_XML_CERT_PATH": "certs/uidai_offline_publickey_2026.cer",
        "ENCRYPTION_KEY": token(48),
        "JWT_SECRET": token(64),
        "JWT_ALGORITHM": "HS256",
        "PLATFORM_ADMIN_KEY": token(48),
        "ACCESS_TOKEN_EXPIRE_MINUTES": "15",
        "REFRESH_TOKEN_EXPIRE_DAYS": "1",
        "API_PREFIX": "/api/v1",
        "APP_VERSION": "3.0.0",
        "DOCS_ENABLED": "false",
        "RATE_LIMIT_PER_MINUTE": "60",
        "MAX_SINGLE_UPLOAD_MB": "20",
        "MAX_BULK_UPLOAD_MB": "250",
        "MAX_BULK_FILES": "100",
        "MAX_OFFLINE_XML_BYTES": "5242880",
        "MAX_ZIP_EXPANSION_RATIO": "25",
        "DELETE_SOURCE_AFTER_PROCESSING": "true",
        "WEBHOOK_RETRY_COUNT": "3",
        "CORS_ORIGINS": f"https://{args.domain}",
        "TRUSTED_HOSTS": f"{args.domain},localhost,127.0.0.1,api",
        "ALLOW_LEGACY_CUSTOM_QR": "false",
        "LIVENESS_ENABLED": "false",
        "OVSE_ENABLED": "false",
        "OVSE_ORGANIZATION_NAME": "",
        "OVSE_DOMAIN": "",
        "OVSE_CALLBACK_URL": "",
        "OVSE_PUBLIC_CERT_PATH": "",
        "OVSE_APPLICATION_ID": "",
        "OVSE_INTEGRATION_PATHWAY": "cross-device",
        "BIOMETRIC_PROVIDER": "disabled",
        "BIOMETRIC_PROVIDER_URL": "",
        "BIOMETRIC_PROVIDER_TOKEN": "",
        "BIOMETRIC_PROVIDER_TIMEOUT_SECONDS": "20",
        "BIOMETRIC_PROVIDER_CA_CERT": "",
        "BIOMETRIC_PROVIDER_CLIENT_CERT": "",
        "BIOMETRIC_PROVIDER_CLIENT_KEY": "",
        "API_WORKERS": "1",
        "CELERY_CONCURRENCY": "4",
        "GRAFANA_ADMIN_USER": "admin",
        "GRAFANA_ADMIN_PASSWORD": token(32),
        "GRAFANA_BIND": "127.0.0.1",
        "GRAFANA_PORT": "3001",
        "PROMETHEUS_BIND": "127.0.0.1",
        "PROMETHEUS_PORT": "9090",
        "BACKUP_RETENTION_DAYS": "7",
        "LOG_LEVEL": "INFO",
        "SENTRY_DSN": "",
    }

    output = Path(args.output)
    with output.open("x", encoding="utf-8") as handle:
        handle.write("\n".join(f"{k}={v}" for k, v in values.items()) + "\n")
    try:
        output.chmod(0o600)
    except OSError:
        pass
    print(f"Generated {output} with restricted permissions where supported.")


if __name__ == "__main__":
    main()
