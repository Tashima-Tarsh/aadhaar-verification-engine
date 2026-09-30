import datetime
import logging
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.v1.dependencies.auth import get_current_tenant
from src.api.v1.schemas.verify import (
    BiometricAuthRequestSchema,
    BiometricAuthResponseSchema,
    VerifyResponseSchema,
)
from src.config.settings import settings
from src.core.database import get_db
from src.db.models import Tenant
from src.db.repositories.verification_repo import VerificationRepository
from src.services.biometric_service import BiometricAuthenticationService
from src.utils.crypto import encrypt_value
from src.utils.storage import StorageError, storage
from src.workers.tasks import process_verification_task

logger = logging.getLogger(__name__)
router = APIRouter()


def detect_source_type(file_bytes: bytes, filename: str) -> str:
    name = (filename or "").lower()
    if file_bytes.startswith(b"PK\x03\x04") or name.endswith(".zip"):
        return "OFFLINE_EKYC_ZIP"
    if file_bytes.lstrip().startswith(b"<") or name.endswith(".xml"):
        return "OFFLINE_EKYC_XML"
    raise HTTPException(
        status_code=422,
        detail=(
            "For backend cryptographic verification upload UIDAI Paperless Offline e-KYC ZIP/XML. "
            "Aadhaar Secure QR images/PDFs must be scanned with UIDAI's official Aadhaar App/QR Scanner."
        ),
    )


def _latest_biometric(request):
    attempts = sorted(request.biometric_attempts or [], key=lambda a: a.created_at, reverse=True)
    return attempts[0] if attempts else None


def _response(request) -> dict:
    result = request.result
    biometric = _latest_biometric(request)
    return {
        "request_id": request.id,
        "reference_id": request.reference_id,
        "status": request.status,
        "credential_status": request.credential_status,
        "trust_level": request.trust_level,
        "signature_valid": result.signature_valid if result else None,
        "qr_valid": result.qr_valid if result else None,
        "name": result.full_name if result else None,
        "dob": result.dob if result else None,
        "gender": result.gender if result else None,
        "masked_aadhaar": result.masked_uid if result else None,
        "address": result.address_json if result else None,
        "risk_score": result.risk_score if result and result.risk_score else "NOT_APPLICABLE",
        "biometric_status": biometric.status if biometric else None,
        "biometric_mode": biometric.mode if biometric else None,
        "biometric_transaction_id": biometric.transaction_id if biometric else None,
        "processing_time_ms": result.processing_time_ms if result and result.processing_time_ms else 0,
        "error_code": result.error_code if result else None,
        "error_message": result.error_message if result else None,
    }


@router.post("/verify", response_model=VerifyResponseSchema, status_code=status.HTTP_202_ACCEPTED)
async def verify_aadhaar(
    file: UploadFile = File(...),
    reference_id: str = Form(..., min_length=1, max_length=128),
    consent_confirmed: bool = Form(...),
    consent_text_version: str = Form("v1", max_length=32),
    booking_id: str | None = Form(None, max_length=128),
    operator_ref: str | None = Form(None, max_length=128),
    share_code: str | None = Form(None, max_length=64),
    tenant: Tenant = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db),
):
    if not consent_confirmed:
        raise HTTPException(status_code=422, detail="Explicit Aadhaar-holder consent is required")

    repo = VerificationRepository(db)
    existing = await repo.get_request_by_reference(reference_id, tenant.id)
    if existing:
        return _response(existing)

    file_bytes = await file.read(settings.MAX_SINGLE_UPLOAD_MB * 1024 * 1024 + 1)
    if len(file_bytes) > settings.MAX_SINGLE_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(status_code=413, detail="File exceeds configured upload limit")
    source_type = detect_source_type(file_bytes, file.filename or "")
    if source_type == "OFFLINE_EKYC_ZIP" and not share_code:
        raise HTTPException(status_code=422, detail="Offline e-KYC share code is required for ZIP upload")

    try:
        storage_key = storage.save_upload(file_bytes, file.filename or "offline-ekyc", tenant_id=str(tenant.id))
    except StorageError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    retention_until = None
    if settings.SOURCE_RETENTION_HOURS > 0:
        retention_until = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=settings.SOURCE_RETENTION_HOURS)

    request, created = await repo.create_request(
        {
            "reference_id": reference_id,
            "tenant_id": tenant.id,
            "booking_id": booking_id,
            "operator_ref": operator_ref,
            "source_type": source_type,
            "storage_key": storage_key,
            "status": "PENDING",
            "credential_status": "NOT_VERIFIED",
            "trust_level": "NONE",
            "consent_purpose": "HOTEL_CHECKIN",
            "consent_text_version": consent_text_version,
            "consent_given_at": datetime.datetime.now(datetime.timezone.utc),
            "retention_until": retention_until,
        }
    )
    if not created:
        try:
            storage.delete(storage_key)
        except Exception:
            pass
        return _response(request)

    await repo.create_audit_log(
        {
            "request_id": request.id,
            "event_type": "CONSENT_RECORDED",
            "event_metadata": {"purpose": "HOTEL_CHECKIN", "consent_version": consent_text_version},
        }
    )

    encrypted_share_code = encrypt_value(share_code) if share_code else None
    try:
        process_verification_task.apply_async(
            kwargs={
                "request_id": str(request.id),
                "share_code_encrypted": encrypted_share_code,
                "webhook_url": tenant.webhook_url,
                "webhook_secret": tenant.webhook_secret,
            },
            queue="aadhaar_verification",
        )
    except Exception as exc:
        await repo.finalize_request(request.id, status="FAILED", credential_status="ERROR", trust_level="NONE")
        try:
            storage.delete(storage_key)
        except Exception:
            pass
        raise HTTPException(status_code=503, detail="Verification queue is unavailable") from exc

    request = await repo.get_request_by_id(request.id, tenant.id)
    return _response(request)


@router.get("/verify/{request_id}/status", response_model=VerifyResponseSchema)
async def get_verification_status(
    request_id: uuid.UUID,
    tenant: Tenant = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db),
):
    request = await VerificationRepository(db).get_request_by_id(request_id, tenant.id)
    if request is None:
        raise HTTPException(status_code=404, detail="Request not found")
    return _response(request)


@router.get("/verify/{request_id}/result", response_model=VerifyResponseSchema)
async def get_verification_result(
    request_id: uuid.UUID,
    tenant: Tenant = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db),
):
    request = await VerificationRepository(db).get_request_by_id(request_id, tenant.id)
    if request is None:
        raise HTTPException(status_code=404, detail="Request not found")
    if request.status not in {"COMPLETED", "FAILED"}:
        raise HTTPException(status_code=409, detail=f"Verification is {request.status}")
    return _response(request)


@router.post("/verify/{request_id}/biometric-auth", response_model=BiometricAuthResponseSchema)
async def biometric_authenticate(
    request_id: uuid.UUID,
    body: BiometricAuthRequestSchema,
    tenant: Tenant = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db),
):
    repo = VerificationRepository(db)
    request = await repo.get_request_by_id(request_id, tenant.id)
    if request is None:
        raise HTTPException(status_code=404, detail="Request not found")
    if request.credential_status != "VERIFIED":
        raise HTTPException(status_code=409, detail="Credential must be cryptographically verified first")

    attempt = await repo.create_biometric_attempt(request.id, mode=body.mode, transaction_id=body.aua_transaction_id)
    try:
        gateway = await BiometricAuthenticationService().authenticate(
            mode=body.mode,
            rd_encrypted_pid=body.rd_encrypted_pid,
            aua_transaction_id=body.aua_transaction_id,
            device_code=body.device_code,
            reference_id=request.reference_id,
        )
    except HTTPException as exc:
        await repo.complete_biometric_attempt(
            attempt.id, status="ERROR", error_code="BIOMETRIC_PROVIDER_ERROR", error_message=str(exc.detail)
        )
        raise

    auth_status = "SUCCESS" if gateway.success else "FAILURE"
    await repo.complete_biometric_attempt(attempt.id, status=auth_status, response_code=gateway.response_code)
    if gateway.success:
        await repo.set_identity_authenticated(request.id)

    await repo.create_audit_log(
        {
            "request_id": request.id,
            "event_type": "BIOMETRIC_AUTH_COMPLETED",
            "event_metadata": {
                "mode": body.mode,
                "status": auth_status,
                "response_code": gateway.response_code,
                "transaction_id": gateway.transaction_id,
            },
        }
    )
    refreshed = await repo.get_request_by_id(request.id, tenant.id)
    return {
        "request_id": request.id,
        "status": auth_status,
        "mode": body.mode,
        "transaction_id": gateway.transaction_id,
        "response_code": gateway.response_code,
        "trust_level": refreshed.trust_level,
        "message": gateway.message,
    }
