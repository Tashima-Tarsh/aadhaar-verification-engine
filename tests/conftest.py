"""Isolated test configuration; never load credentials from a developer .env."""
import os

TEST_ENV = {
    'ENVIRONMENT': 'test',
    'DATABASE_URL': 'sqlite+aiosqlite:///:memory:',
    'REDIS_URL': 'redis://127.0.0.1:6379/15',
    'STORAGE_ENDPOINT': 'http://127.0.0.1:9000',
    'STORAGE_ACCESS_KEY': 'unit-test-access', 'STORAGE_SECRET_KEY': 'unit-test-secret',
    'STORAGE_BUCKET': 'unit-test-bucket', 'ENCRYPTION_KEY': 'a' * 64,
    'JWT_SECRET': 'unit-test-jwt-secret-do-not-deploy',
    'PLATFORM_ADMIN_KEY': 'unit-test-admin-secret-do-not-deploy',
    'UIDAI_PUBLIC_KEY_PATH': 'certs/uidai_offline_publickey_2026.cer',
    'UIDAI_OFFLINE_XML_CERT_PATH': 'certs/uidai_offline_publickey_2026.cer',
    'TRUSTED_HOSTS': 'localhost,127.0.0.1,test',
    'ALLOW_LEGACY_CUSTOM_QR': 'false', 'LIVENESS_ENABLED': 'false',
    'BIOMETRIC_PROVIDER': 'disabled', 'OVSE_ENABLED': 'false',
    'RATE_LIMIT_PER_MINUTE': '10000', 'DOCS_ENABLED': 'true',
}
os.environ.update(TEST_ENV)
