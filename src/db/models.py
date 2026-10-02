"""Database models for multi-tenant Aadhaar identity verification."""
import datetime
import os
import uuid

from sqlalchemy import (
    Boolean, Column, DateTime, Float, ForeignKey, Integer, JSON, String, Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import declarative_base, relationship

_db_url = os.environ.get("DATABASE_URL", "")
if _db_url.startswith("postgresql"):
    from sqlalchemy.dialects.postgresql import JSONB
else:
    JSONB = JSON

from src.config.settings import settings
if settings.RUNTIME_MODE == "single":
    from src.utils.private_fields import PrivateText, PrivateJSON
    ResultText = PrivateText
    ResultJSON = PrivateJSON
else:
    ResultText = String
    ResultJSON = JSONB

Base = declarative_base()


class Tenant(Base):
    __tablename__ = "tenants"
    __table_args__ = (
        UniqueConstraint("name", name="uq_tenant_name"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(100), nullable=False, index=True)
    api_key_hash = Column(String(64), nullable=False, unique=True, index=True)
    webhook_url = Column(String(500), nullable=True)
    webhook_secret = Column(String(255), nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)

    requests = relationship("VerificationRequest", back_populates="tenant")
    bulk_jobs = relationship("BulkJob", back_populates="tenant")


class BulkJob(Base):
    __tablename__ = "bulk_jobs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)
    status = Column(String(20), default="QUEUED", nullable=False)
    total_count = Column(Integer, default=0, nullable=False)
    completed_count = Column(Integer, default=0, nullable=False)
    failed_count = Column(Integer, default=0, nullable=False)
    webhook_url = Column(String(500), nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)
    completed_at = Column(DateTime, nullable=True)

    tenant = relationship("Tenant", back_populates="bulk_jobs")
    requests = relationship("VerificationRequest", back_populates="bulk_job")


class VerificationRequest(Base):
    __tablename__ = "verification_requests"
    __table_args__ = (
        UniqueConstraint("tenant_id", "reference_id", name="uq_verification_tenant_reference"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)
    bulk_job_id = Column(UUID(as_uuid=True), ForeignKey("bulk_jobs.id"), nullable=True, index=True)
    reference_id = Column(String(128), nullable=False, index=True)
    source_type = Column(String(24), nullable=False)
    status = Column(String(20), default="PENDING", nullable=False, index=True)
    verification_outcome = Column(String(32), nullable=True, index=True)

    # Purpose/consent evidence. Consent is required before offline Aadhaar verification.
    purpose = Column(String(64), default="IDENTITY_VERIFICATION", nullable=False)
    consent_obtained = Column(Boolean, default=False, nullable=False)
    consent_timestamp = Column(DateTime, nullable=True)
    consent_version = Column(String(32), nullable=True)

    # Never store biometric samples/templates here. Only an authorised provider result/reference.
    biometric_mode = Column(String(20), nullable=True)  # FACE/FINGERPRINT/IRIS/OTP/NONE
    biometric_result = Column(String(24), nullable=True)  # SUCCESS/FAILURE/NOT_PERFORMED
    biometric_transaction_ref = Column(String(128), nullable=True)

    document_storage_key = Column(String(500), nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False, index=True)
    started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)

    tenant = relationship("Tenant", back_populates="requests")
    bulk_job = relationship("BulkJob", back_populates="requests")
    result = relationship("VerificationResult", uselist=False, back_populates="request")
    audit_logs = relationship("AuditLog", back_populates="request")


class VerificationResult(Base):
    __tablename__ = "verification_results"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    request_id = Column(
        UUID(as_uuid=True), ForeignKey("verification_requests.id"), unique=True, nullable=False
    )
    full_name = Column(ResultText(200), nullable=True)
    masked_uid = Column(ResultText(20), nullable=True)
    dob = Column(ResultText(20), nullable=True)
    gender = Column(ResultText(10), nullable=True)
    address_json = Column(ResultJSON, nullable=True)
    photo_storage_key = Column(String(500), nullable=True)

    credential_signature_valid = Column(Boolean, nullable=True)
    qr_valid = Column(Boolean, nullable=True)
    qr_version = Column(String(32), nullable=True)
    risk_score = Column(String(20), nullable=True)
    risk_numeric = Column(Integer, nullable=True)
    liveness_result = Column(String(20), nullable=True)
    image_quality_score = Column(Float, nullable=True)
    processing_time_ms = Column(Integer, nullable=True)
    error_code = Column(String(50), nullable=True)
    error_message = Column(Text, nullable=True)

    request = relationship("VerificationRequest", back_populates="result")


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    request_id = Column(
        UUID(as_uuid=True), ForeignKey("verification_requests.id"), nullable=True, index=True
    )
    event_type = Column(String(50), nullable=False, index=True)
    event_metadata = Column(JSONB, nullable=True)
    timestamp = Column(DateTime, default=datetime.datetime.utcnow, nullable=False, index=True)

    request = relationship("VerificationRequest", back_populates="audit_logs")


class LocalJob(Base):
    """Durable single-user work queue, committed with its verification request."""
    __tablename__ = "local_jobs"
    request_id = Column(UUID(as_uuid=True), ForeignKey("verification_requests.id"), primary_key=True)
    payload_json = Column(JSON, nullable=False)
    state = Column(String(16), default="QUEUED", nullable=False, index=True)
    attempts = Column(Integer, default=0, nullable=False)
    available_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)


class UsedRefreshToken(Base):
    __tablename__ = "used_refresh_tokens"
    jti = Column(String(128), primary_key=True)
    expires_at = Column(DateTime, nullable=False, index=True)
