from enum import Enum
from typing import Any, Dict, Optional

from pydantic import BaseModel, Field, UUID4


class VerificationStatus(str, Enum):
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    PENDING = "PENDING"
    PROCESSING = "PROCESSING"


class PhotoStatus(str, Enum):
    AVAILABLE = "AVAILABLE"
    NOT_AVAILABLE = "NOT_AVAILABLE"
    FAILED = "FAILED"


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
    house: Optional[str] = None
    street: Optional[str] = None
    landmark: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    district: Optional[str] = None
    pincode: Optional[str] = None
    status: AddressStatus = AddressStatus.UNAVAILABLE


class VerifyResponseSchema(BaseModel):
    request_id: UUID4
    reference_id: str
    status: VerificationStatus
    verification_outcome: Optional[str] = None
    credential_signature_valid: Optional[bool] = None
    qr_valid: Optional[bool] = None
    name: Optional[str] = None
    dob: Optional[str] = None
    gender: Optional[str] = None
    masked_aadhaar: Optional[str] = None
    photo_status: PhotoStatus = PhotoStatus.NOT_AVAILABLE
    address: Optional[AddressSchema] = None
    risk_score: RiskScore = RiskScore.NOT_APPLICABLE
    liveness_result: Optional[str] = None
    biometric_mode: Optional[str] = None
    biometric_result: Optional[str] = None
    image_quality_score: Optional[float] = None
    processing_time_ms: int = 0
    error_code: Optional[str] = None
    error_message: Optional[str] = None

    class Config:
        from_attributes = True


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


class TenantCreateSchema(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    webhook_url: Optional[str] = None
    webhook_secret: Optional[str] = None


class TenantResponseSchema(BaseModel):
    id: UUID4
    name: str
    api_key: str
    webhook_url: Optional[str] = None
    is_active: bool
    created_at: str

    class Config:
        from_attributes = True


class ReportSummarySchema(BaseModel):
    total_verifications: int
    completed: int
    failed: int
    risk_breakdown: Dict[str, int]
    avg_processing_time_ms: float
    period_days: int
