from enum import Enum
from typing import Dict, Optional

from pydantic import BaseModel, Field, UUID4, field_validator


class VerificationStatus(str, Enum):
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    PENDING = "PENDING"
    PROCESSING = "PROCESSING"


class CredentialStatus(str, Enum):
    VERIFIED = "VERIFIED"
    INVALID_SIGNATURE = "INVALID_SIGNATURE"
    EXTERNAL_UIDAI_SCANNER_REQUIRED = "EXTERNAL_UIDAI_SCANNER_REQUIRED"
    NOT_VERIFIED = "NOT_VERIFIED"
    ERROR = "ERROR"


class TrustLevel(str, Enum):
    NONE = "NONE"
    CREDENTIAL = "CREDENTIAL"
    IDENTITY_AUTHENTICATED = "IDENTITY_AUTHENTICATED"


class AddressStatus(str, Enum):
    COMPLETE = "COMPLETE"
    PARTIAL = "PARTIAL"
    UNAVAILABLE = "UNAVAILABLE"


class RiskScore(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class AddressSchema(BaseModel):
    full: Optional[str] = None
    state: Optional[str] = None
    district: Optional[str] = None
    pincode: Optional[str] = None
    status: AddressStatus


class VerifyResponseSchema(BaseModel):
    request_id: UUID4
    reference_id: str
    status: VerificationStatus
    credential_status: CredentialStatus = CredentialStatus.NOT_VERIFIED
    trust_level: TrustLevel = TrustLevel.NONE
    signature_valid: Optional[bool] = None
    qr_valid: Optional[bool] = None
    name: Optional[str] = None
    dob: Optional[str] = None
    gender: Optional[str] = None
    masked_aadhaar: Optional[str] = None
    address: Optional[AddressSchema] = None
    risk_score: RiskScore = RiskScore.NOT_APPLICABLE
    biometric_status: Optional[str] = None
    biometric_mode: Optional[str] = None
    biometric_transaction_id: Optional[str] = None
    processing_time_ms: int = 0
    error_code: Optional[str] = None
    error_message: Optional[str] = None


class BulkSubmitResponseSchema(BaseModel):
    job_id: UUID4
    status: str
    total_count: int
    message: str


class BulkStatusSchema(BaseModel):
    job_id: UUID4
    status: str
    total_count: int
    completed_count: int
    failed_count: int
    created_at: str
    completed_at: Optional[str] = None


class TokenSchema(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class RefreshTokenSchema(BaseModel):
    refresh_token: str = Field(..., min_length=20, max_length=4096)


class TenantCreateSchema(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    webhook_url: Optional[str] = None
    webhook_secret: Optional[str] = Field(default=None, max_length=255)


class TenantResponseSchema(BaseModel):
    id: UUID4
    name: str
    api_key: str
    webhook_url: Optional[str] = None
    is_active: bool
    created_at: str


class UserCreateSchema(BaseModel):
    email: str = Field(..., min_length=5, max_length=320)
    password: str = Field(..., min_length=12, max_length=128)
    role: str = Field(default="OPERATOR", max_length=20)

    @field_validator("role")
    @classmethod
    def validate_role(cls, value: str) -> str:
        value = value.upper()
        if value not in {"ADMIN", "OPERATOR", "AUDITOR"}:
            raise ValueError("Role must be ADMIN, OPERATOR or AUDITOR")
        return value


class UserResponseSchema(BaseModel):
    id: UUID4
    tenant_id: UUID4
    email: str
    role: str
    is_active: bool


class BiometricAuthRequestSchema(BaseModel):
    mode: str = Field(..., description="FACE, FINGERPRINT, IRIS or OTP")
    rd_encrypted_pid: str = Field(..., min_length=1, max_length=1_500_000)
    aua_transaction_id: str = Field(..., min_length=8, max_length=128)
    consent_confirmed: bool
    device_code: Optional[str] = Field(default=None, max_length=128)

    @field_validator("mode")
    @classmethod
    def validate_mode(cls, value: str) -> str:
        normalized = value.upper()
        if normalized not in {"FACE", "FINGERPRINT", "IRIS", "OTP"}:
            raise ValueError("Unsupported biometric authentication mode")
        return normalized

    @field_validator("consent_confirmed")
    @classmethod
    def require_consent(cls, value: bool) -> bool:
        if value is not True:
            raise ValueError("Explicit Aadhaar-holder consent is required")
        return value


class BiometricAuthResponseSchema(BaseModel):
    request_id: UUID4
    status: str
    mode: str
    transaction_id: Optional[str] = None
    response_code: Optional[str] = None
    trust_level: TrustLevel
    message: Optional[str] = None


class ReportSummarySchema(BaseModel):
    total_verifications: int
    completed: int
    failed: int
    risk_breakdown: Dict[str, int]
    avg_processing_time_ms: float
    period_days: int
