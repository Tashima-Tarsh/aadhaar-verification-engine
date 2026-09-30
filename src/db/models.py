import datetime
import os
import uuid

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import declarative_base, relationship

_db_url = os.environ.get("DATABASE_URL", "")
if _db_url.startswith("postgresql"):
    from sqlalchemy.dialects.postgresql import JSONB
else:
    JSONB = JSON

Base = declarative_base()


def utcnow() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


class Tenant(Base):
    __tablename__ = "tenants"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(100), nullable=False, unique=True, index=True)
    api_key_hash = Column(String(64), nullable=False, unique=True, index=True)
    webhook_url = Column(String(500), nullable=True)
    webhook_secret = Column(String(255), nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    requests = relationship("VerificationRequest", back_populates="tenant")
    bulk_jobs = relationship("BulkJob", back_populates="tenant")
    users = relationship("HotelUser", back_populates="tenant", cascade="all, delete-orphan")


class HotelUser(Base):
    __tablename__ = "hotel_users"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)
    email = Column(String(320), nullable=False, unique=True, index=True)
    password_hash = Column(String(255), nullable=False)
    role = Column(String(20), nullable=False, default="OPERATOR")
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    tenant = relationship("Tenant", back_populates="users")


class BulkJob(Base):
    __tablename__ = "bulk_jobs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)
    status = Column(String(20), default="QUEUED", nullable=False)
    total_count = Column(Integer, default=0, nullable=False)
    completed_count = Column(Integer, default=0, nullable=False)
    failed_count = Column(Integer, default=0, nullable=False)
    webhook_url = Column(String(500), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    completed_at = Column(DateTime(timezone=True), nullable=True)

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
    booking_id = Column(String(128), nullable=True, index=True)
    operator_ref = Column(String(128), nullable=True)
    source_type = Column(String(32), nullable=False)
    storage_key = Column(String(500), nullable=True)
    status = Column(String(20), default="PENDING", nullable=False, index=True)
    credential_status = Column(String(32), default="NOT_VERIFIED", nullable=False)
    trust_level = Column(String(32), default="NONE", nullable=False)
    consent_purpose = Column(String(100), nullable=False, default="HOTEL_CHECKIN")
    consent_text_version = Column(String(32), nullable=False, default="v1")
    consent_given_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
    started_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    retention_until = Column(DateTime(timezone=True), nullable=True)

    tenant = relationship("Tenant", back_populates="requests")
    bulk_job = relationship("BulkJob", back_populates="requests")
    result = relationship("VerificationResult", uselist=False, back_populates="request", cascade="all, delete-orphan")
    biometric_attempts = relationship("BiometricAuthAttempt", back_populates="request", cascade="all, delete-orphan")
    audit_logs = relationship("AuditLog", back_populates="request", cascade="all, delete-orphan")


class VerificationResult(Base):
    __tablename__ = "verification_results"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    request_id = Column(UUID(as_uuid=True), ForeignKey("verification_requests.id"), unique=True, nullable=False)
    full_name = Column(String(200), nullable=True)
    masked_uid = Column(String(20), nullable=True)
    reference_id_uidai = Column(String(64), nullable=True)
    dob = Column(String(20), nullable=True)
    gender = Column(String(10), nullable=True)
    address_json = Column(JSONB, nullable=True)
    photo_storage_key = Column(String(500), nullable=True)
    credential_type = Column(String(32), nullable=True)
    signature_valid = Column(Boolean, nullable=True)
    qr_valid = Column(Boolean, nullable=True)
    risk_score = Column(String(20), nullable=True)
    risk_numeric = Column(Integer, nullable=True)
    liveness_result = Column(String(20), nullable=True)
    image_quality_score = Column(Float, nullable=True)
    processing_time_ms = Column(Integer, nullable=True)
    error_code = Column(String(64), nullable=True)
    error_message = Column(Text, nullable=True)

    request = relationship("VerificationRequest", back_populates="result")


class BiometricAuthAttempt(Base):
    __tablename__ = "biometric_auth_attempts"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    request_id = Column(UUID(as_uuid=True), ForeignKey("verification_requests.id"), nullable=False, index=True)
    mode = Column(String(20), nullable=False)
    provider = Column(String(50), nullable=False, default="AUA_GATEWAY")
    status = Column(String(20), nullable=False, default="PENDING")
    transaction_id = Column(String(128), nullable=True, index=True)
    response_code = Column(String(64), nullable=True)
    error_code = Column(String(64), nullable=True)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    completed_at = Column(DateTime(timezone=True), nullable=True)

    request = relationship("VerificationRequest", back_populates="biometric_attempts")


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    request_id = Column(UUID(as_uuid=True), ForeignKey("verification_requests.id"), nullable=True, index=True)
    event_type = Column(String(64), nullable=False, index=True)
    event_metadata = Column(JSONB, nullable=True)
    timestamp = Column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)

    request = relationship("VerificationRequest", back_populates="audit_logs")
