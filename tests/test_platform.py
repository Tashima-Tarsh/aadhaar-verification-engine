import base64
import datetime
import io
import os
import uuid

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.x509.oid import NameOID
from fastapi import HTTPException
from lxml import etree
from pydantic import ValidationError
from signxml import XMLSigner, methods
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///:memory:")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/0")
os.environ.setdefault("STORAGE_ENDPOINT", "http://localhost:9000")
os.environ.setdefault("STORAGE_ACCESS_KEY", "test-access")
os.environ.setdefault("STORAGE_SECRET_KEY", "test-secret")
os.environ.setdefault("STORAGE_BUCKET", "test-bucket")
os.environ.setdefault("ENCRYPTION_KEY", "test-encryption-key")
os.environ.setdefault("JWT_SECRET", "test-jwt-secret-at-least-32-characters-long")
os.environ.setdefault("PLATFORM_ADMIN_KEY", "test-platform-admin-key")
os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("REQUIRE_HTTPS_WEBHOOKS", "false")

from src.api.v1.dependencies.auth import require_platform_admin
from src.api.v1.routes.verify import detect_source_type
from src.api.v1.schemas.verify import BiometricAuthRequestSchema
from src.config.settings import settings
from src.db.models import Base, Tenant
from src.db.repositories.verification_repo import VerificationRepository
from src.engines.document_processor import DocumentProcessor, InvalidAadhaarSignature
from src.services.biometric_service import BiometricAuthenticationService
from src.services.webhook_service import UnsafeWebhookURL, validate_webhook_url


def make_test_certificate(tmp_path):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Test UIDAI Offline CA")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=30))
        .sign(key, hashes.SHA256())
    )
    key_pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    cert_pem = cert.public_bytes(serialization.Encoding.PEM)
    cert_path = tmp_path / "offline-test.cer"
    cert_path.write_bytes(cert_pem)
    return key, key_pem, cert_pem, cert_path


def unsigned_identity_xml() -> bytes:
    return (
        b'<OfflinePaperlessKyc referenceId="123420261001121212">'
        b'<UidData>'
        b'<Poi name="Asha Sharma" dob="1990-01-02" gender="F" />'
        b'<Poa house="12" street="MG Road" vtc="Pune" dist="Pune" state="Maharashtra" pc="411001" />'
        b'<Pht>cGhvdG8=</Pht>'
        b'</UidData>'
        b'</OfflinePaperlessKyc>'
    )


def make_xmldsig_offline_xml(tmp_path):
    _, key_pem, cert_pem, cert_path = make_test_certificate(tmp_path)
    root = etree.fromstring(unsigned_identity_xml())
    signed = XMLSigner(
        method=methods.enveloped,
        signature_algorithm="rsa-sha256",
        digest_algorithm="sha256",
    ).sign(root, key=key_pem, cert=cert_pem)
    return etree.tostring(signed), cert_path


def make_legacy_offline_xml(tmp_path):
    key, _, _, cert_path = make_test_certificate(tmp_path)
    unsigned = unsigned_identity_xml()
    signature = key.sign(unsigned, padding.PKCS1v15(), hashes.SHA256())
    encoded = base64.b64encode(signature)
    marker = b'>'
    position = unsigned.find(marker)
    signed = unsigned[:position] + b' s="' + encoded + b'"' + unsigned[position:]
    return signed, cert_path


def test_xmldsig_offline_ekyc_is_verified_and_extracted(tmp_path):
    xml_bytes, cert_path = make_xmldsig_offline_xml(tmp_path)
    result = DocumentProcessor(str(cert_path)).process_xml(xml_bytes)
    assert result["signature_valid"] is True
    assert result["name"] == "Asha Sharma"
    assert result["masked_uid"] == "XXXX XXXX 1234"
    assert result["address"]["pincode"] == "411001"


def test_legacy_uidai_signature_is_verified(tmp_path):
    xml_bytes, cert_path = make_legacy_offline_xml(tmp_path)
    result = DocumentProcessor(str(cert_path)).process_xml(xml_bytes)
    assert result["signature_valid"] is True
    assert result["name"] == "Asha Sharma"
    assert result["masked_uid"] == "XXXX XXXX 1234"


@pytest.mark.parametrize("factory", [make_xmldsig_offline_xml, make_legacy_offline_xml])
def test_tampered_offline_ekyc_is_rejected(tmp_path, factory):
    xml_bytes, cert_path = factory(tmp_path)
    tampered = xml_bytes.replace(b"Asha Sharma", b"Mallory Shah")
    with pytest.raises(InvalidAadhaarSignature):
        DocumentProcessor(str(cert_path)).process_xml(tampered)


def test_encrypted_offline_zip_is_verified(tmp_path):
    import pyzipper

    xml_bytes, cert_path = make_xmldsig_offline_xml(tmp_path)
    buf = io.BytesIO()
    with pyzipper.AESZipFile(
        buf,
        "w",
        compression=pyzipper.ZIP_DEFLATED,
        encryption=pyzipper.WZ_AES,
    ) as zf:
        zf.setpassword(b"2468")
        zf.writestr("offline.xml", xml_bytes)
    result = DocumentProcessor(str(cert_path)).process_zip(buf.getvalue(), "2468")
    assert result["signature_valid"] is True
    assert result["masked_uid"] == "XXXX XXXX 1234"


def test_zip_traversal_is_rejected(tmp_path):
    import pyzipper

    xml_bytes, cert_path = make_xmldsig_offline_xml(tmp_path)
    buf = io.BytesIO()
    with pyzipper.AESZipFile(
        buf,
        "w",
        compression=pyzipper.ZIP_DEFLATED,
        encryption=pyzipper.WZ_AES,
    ) as zf:
        zf.setpassword(b"2468")
        zf.writestr("../offline.xml", xml_bytes)
    with pytest.raises(ValueError):
        DocumentProcessor(str(cert_path)).process_zip(buf.getvalue(), "2468")


def test_zip_source_detection():
    assert detect_source_type(b"PK\x03\x04payload", "guest.zip") == "OFFLINE_EKYC_ZIP"


def test_xml_source_detection():
    assert detect_source_type(b"  <OfflinePaperlessKyc/>", "guest.xml") == "OFFLINE_EKYC_XML"


def test_image_is_not_claimed_as_authoritative_qr_verification():
    with pytest.raises(HTTPException) as exc:
        detect_source_type(b"\xff\xd8\xffjpeg", "aadhaar.jpg")
    assert exc.value.status_code == 422
    assert "official" in str(exc.value.detail).lower()


@pytest.mark.asyncio
async def test_platform_admin_rejects_wrong_key():
    with pytest.raises(HTTPException) as exc:
        await require_platform_admin("wrong")
    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_platform_admin_accepts_configured_key():
    assert await require_platform_admin("test-platform-admin-key") is None


def test_biometric_request_requires_explicit_consent():
    with pytest.raises(ValidationError):
        BiometricAuthRequestSchema(
            mode="FACE",
            rd_encrypted_pid="encrypted-rd-pid",
            aua_transaction_id="TXN-12345678",
            consent_confirmed=False,
        )


@pytest.mark.asyncio
async def test_biometric_provider_never_fakes_success_when_disabled(monkeypatch):
    monkeypatch.setattr(settings, "BIOMETRIC_AUTH_ENABLED", False)
    with pytest.raises(HTTPException) as exc:
        await BiometricAuthenticationService().authenticate(
            mode="FACE",
            rd_encrypted_pid="encrypted-rd-pid",
            aua_transaction_id="TXN-12345678",
            device_code="DEVICE-1",
            reference_id="HOTEL-1",
        )
    assert exc.value.status_code == 503


def test_production_webhook_requires_allowlist(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "REQUIRE_HTTPS_WEBHOOKS", True)
    monkeypatch.setattr(settings, "WEBHOOK_ALLOWED_HOSTS", "pms.example.com")
    assert validate_webhook_url("https://pms.example.com/aadhaar")
    with pytest.raises(UnsafeWebhookURL):
        validate_webhook_url("https://127.0.0.1/internal")
    with pytest.raises(UnsafeWebhookURL):
        validate_webhook_url("https://evil.example.net/hook")


@pytest.mark.asyncio
async def test_reference_idempotency_is_enforced_in_database():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    try:
        async with factory() as session:
            tenant = Tenant(name="Hotel One", api_key_hash="a" * 64)
            session.add(tenant)
            await session.commit()
            await session.refresh(tenant)

            repo = VerificationRepository(session)
            first, created_first = await repo.create_request(
                {
                    "tenant_id": tenant.id,
                    "reference_id": "BOOKING-123",
                    "source_type": "OFFLINE_EKYC_XML",
                    "status": "PENDING",
                    "credential_status": "NOT_VERIFIED",
                    "trust_level": "NONE",
                    "consent_purpose": "HOTEL_CHECKIN",
                    "consent_text_version": "v1",
                }
            )
            second, created_second = await repo.create_request(
                {
                    "tenant_id": tenant.id,
                    "reference_id": "BOOKING-123",
                    "source_type": "OFFLINE_EKYC_XML",
                    "status": "PENDING",
                    "credential_status": "NOT_VERIFIED",
                    "trust_level": "NONE",
                    "consent_purpose": "HOTEL_CHECKIN",
                    "consent_text_version": "v1",
                }
            )
            assert created_first is True
            assert created_second is False
            assert second.id == first.id
    finally:
        await engine.dispose()
