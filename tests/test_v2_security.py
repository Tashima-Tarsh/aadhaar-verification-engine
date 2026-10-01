from io import BytesIO
import os
import uuid

import pytest
from fastapi import HTTPException, Response, UploadFile
from starlette.requests import Request

os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///:memory:")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/0")
os.environ.setdefault("STORAGE_ENDPOINT", "http://localhost:9000")
os.environ.setdefault("STORAGE_ACCESS_KEY", "test-access")
os.environ.setdefault("STORAGE_SECRET_KEY", "test-secret")
os.environ.setdefault("STORAGE_BUCKET", "test-bucket")
os.environ.setdefault("ENCRYPTION_KEY", "a" * 64)
os.environ.setdefault("JWT_SECRET", "test-jwt-secret-minimum-32-characters")
os.environ.setdefault("PLATFORM_ADMIN_KEY", "test-platform-admin-key-minimum-32")
os.environ.setdefault("UIDAI_PUBLIC_KEY_PATH", "certs/uidai_offline_publickey_2026.cer")
os.environ.setdefault("UIDAI_OFFLINE_XML_CERT_PATH", "certs/uidai_offline_publickey_2026.cer")
os.environ.setdefault("ALLOW_LEGACY_CUSTOM_QR", "false")

from src.api.v1.routes.auth import _require_csrf, _set_browser_session
from src.api.v1.schemas.verify import VerifyResponseSchema
from src.api.v1.routes.verify import _detect_source_type
from src.config.settings import settings
from src.core.orchestrator import VerificationOrchestrator
from src.core.security import create_refresh_token
from src.db.models import Tenant, VerificationRequest
from src.services.biometric_provider import BiometricProvider, BiometricProviderUnavailable
from src.services.webhook_service import _validate_webhook_url
from src.utils.crypto import AuthHandler
from src.utils.uploads import UploadLimitExceeded, read_upload_limited, validate_source_signature


def test_source_detection_supports_offline_ekyc_zip():
    assert _detect_source_type("application/zip", "offline.zip") == "OFFLINE_EKYC_ZIP"
    assert _detect_source_type("application/xml", "offline.xml") == "OFFLINE_EKYC_XML"


def test_refresh_token_has_jti_for_single_use_rotation():
    token = create_refresh_token(str(uuid.uuid4()))
    payload = AuthHandler.decode_token(token)
    assert payload
    assert payload["type"] == "refresh"
    assert payload.get("jti")


def test_webhook_ssrf_blocks_localhost_and_private_addresses():
    with pytest.raises(ValueError):
        _validate_webhook_url("http://127.0.0.1/internal")
    with pytest.raises(ValueError):
        _validate_webhook_url("https://127.0.0.1/internal")


def test_model_has_idempotency_and_tenant_name_constraints():
    tenant_unique = {c.name for c in Tenant.__table__.constraints if getattr(c, "name", None)}
    request_unique = {
        c.name for c in VerificationRequest.__table__.constraints if getattr(c, "name", None)
    }
    assert "uq_tenant_name" in tenant_unique
    assert "uq_verification_tenant_reference" in request_unique


@pytest.mark.asyncio
async def test_production_image_qr_fails_closed_without_approved_integration():
    assert settings.ALLOW_LEGACY_CUSTOM_QR is False
    result = await VerificationOrchestrator().verify_document(
        b"not-used-because-production-guard-runs-first",
        "IMAGE",
    )
    assert result["status"] == "FAILED"
    assert result["error_code"] == "ERR_QR_REQUIRES_APPROVED_SCANNER"


@pytest.mark.asyncio
async def test_biometric_provider_refuses_to_fake_uidai_auth_when_disabled():
    assert settings.BIOMETRIC_PROVIDER == "disabled"
    with pytest.raises(BiometricProviderUnavailable):
        await BiometricProvider().authenticate("FACE", {"opaque": "payload"})


def test_source_documents_default_to_zero_retention():
    assert settings.DELETE_SOURCE_AFTER_PROCESSING is True


@pytest.mark.asyncio
async def test_upload_reader_rejects_payload_before_unbounded_buffering():
    upload = UploadFile(filename="oversized.xml", file=BytesIO(b"x" * 17))
    with pytest.raises(UploadLimitExceeded):
        await read_upload_limited(upload, 16, chunk_size=4)


def test_source_magic_rejects_extension_spoofing():
    validate_source_signature(b"PK\x03\x04payload", "OFFLINE_EKYC_ZIP")
    validate_source_signature(b"\xef\xbb\xbf  <OfflinePaperlessKyc/>", "OFFLINE_EKYC_XML")
    validate_source_signature(b"%PDF-1.7\n", "PDF")
    validate_source_signature(b"\x89PNG\r\n\x1a\nrest", "IMAGE")

    with pytest.raises(ValueError):
        validate_source_signature(b"not-a-zip", "OFFLINE_EKYC_ZIP")
    with pytest.raises(ValueError):
        validate_source_signature(b"not-xml", "OFFLINE_EKYC_XML")
    with pytest.raises(ValueError):
        validate_source_signature(b"not-pdf", "PDF")
    with pytest.raises(ValueError):
        validate_source_signature(b"not-image", "IMAGE")


def test_production_browser_session_uses_secure_httponly_cookies():
    original_environment = settings.ENVIRONMENT
    try:
        settings.ENVIRONMENT = "production"
        response = Response()
        _set_browser_session(response, "access-token", "refresh-token")
        cookies = [value.decode() for key, value in response.raw_headers if key.lower() == b"set-cookie"]
        access = next(value for value in cookies if value.startswith("id_access="))
        refresh = next(value for value in cookies if value.startswith("id_refresh="))
        csrf = next(value for value in cookies if value.startswith("id_csrf="))

        assert "HttpOnly" in access and "Secure" in access and "SameSite=strict" in access
        assert "HttpOnly" in refresh and "Secure" in refresh and "SameSite=strict" in refresh
        assert "HttpOnly" not in csrf and "Secure" in csrf and "SameSite=strict" in csrf
    finally:
        settings.ENVIRONMENT = original_environment


def test_csrf_requires_matching_cookie_and_header_for_browser_session():
    valid = Request({
        "type": "http",
        "method": "POST",
        "path": "/api/v1/verify",
        "headers": [
            (b"cookie", b"id_csrf=expected"),
            (b"x-csrf-token", b"expected"),
        ],
    })
    _require_csrf(valid)

    invalid = Request({
        "type": "http",
        "method": "POST",
        "path": "/api/v1/verify",
        "headers": [
            (b"cookie", b"id_csrf=expected"),
            (b"x-csrf-token", b"wrong"),
        ],
    })
    with pytest.raises(HTTPException) as exc_info:
        _require_csrf(invalid)
    assert exc_info.value.status_code == 403


def test_failed_verification_response_accepts_missing_address():
    response = VerifyResponseSchema.model_validate({
        "request_id": uuid.uuid4(),
        "reference_id": "SMOKE-FAILED",
        "status": "FAILED",
        "verification_outcome": "ERROR",
        "address": None,
        "risk_score": "NOT_APPLICABLE",
        "processing_time_ms": 0,
        "error_code": "ERR_DOCUMENT_INVALID",
        "error_message": "Invalid signed document",
    })
    assert response.status.value == "FAILED"
    assert response.address is None


def test_empty_address_payload_has_explicit_unavailable_status():
    response = VerifyResponseSchema.model_validate({
        "request_id": uuid.uuid4(),
        "reference_id": "SMOKE-EMPTY-ADDRESS",
        "status": "FAILED",
        "verification_outcome": "ERROR",
        "address": {},
        "processing_time_ms": 0,
    })
    assert response.address is not None
    assert response.address.status.value == "UNAVAILABLE"
