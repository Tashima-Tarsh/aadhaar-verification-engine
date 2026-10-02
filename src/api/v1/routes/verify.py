import logging
import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.v1.dependencies.auth import get_current_tenant
from src.api.v1.schemas.verify import VerifyResponseSchema
from src.config.settings import settings
from src.core.database import get_db
from src.db.models import Tenant
from src.db.repositories.verification_repo import VerificationRepository
from src.utils.crypto import encrypt_value
from src.utils.storage import storage
from src.utils.uploads import UploadLimitExceeded, read_upload_limited, validate_source_signature
from src.services.dispatch import dispatch, persist_local_job

logger = logging.getLogger(__name__)
router = APIRouter()


def _detect_source_type(content_type: str, filename: str) -> str:
    ct = (content_type or "").lower()
    fn = (filename or "").lower()
    if fn.endswith(".zip") or "zip" in ct:
        return "OFFLINE_EKYC_ZIP"
    if fn.endswith(".xml") or "xml" in ct:
        return "OFFLINE_EKYC_XML"
    if "pdf" in ct or fn.endswith(".pdf"):
        return "PDF"
    if ct.startswith("image/") or fn.endswith((".jpg", ".jpeg", ".png", ".webp")):
        return "IMAGE"
    raise HTTPException(status_code=415, detail="Unsupported Aadhaar document type")


@router.post("/verify", response_model=VerifyResponseSchema, status_code=status.HTTP_202_ACCEPTED)
async def verify_aadhaar(
    file: UploadFile = File(...),
    reference_id: str = Form(..., max_length=128),
    password: Optional[str] = Form(None),
    consent_obtained: bool = Form(...),
    consent_version: str = Form("identity-verification-v1", max_length=32),
    purpose: str = Form("IDENTITY_VERIFICATION", max_length=64),
    tenant: Tenant = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db),
):
    """Submit an Aadhaar credential for consent-based identity verification."""
    if not consent_obtained:
        raise HTTPException(
            status_code=400,
            detail="Explicit subject consent is required before Aadhaar offline verification",
        )

    repo = VerificationRepository(db)
    existing = await repo.get_request_by_reference(reference_id, tenant.id)
    if existing:
        return {
            "request_id": existing.id,
            "reference_id": existing.reference_id,
            "status": existing.status,
            "verification_outcome": existing.verification_outcome,
            "processing_time_ms": existing.result.processing_time_ms if existing.result else 0,
        }

    max_bytes = settings.MAX_SINGLE_UPLOAD_MB * 1024 * 1024
    try:
        file_bytes = await read_upload_limited(file, max_bytes)
    except UploadLimitExceeded as exc:
        raise HTTPException(
            status_code=413,
            detail=f"File too large (max {settings.MAX_SINGLE_UPLOAD_MB} MB)",
        ) from exc
    if not file_bytes:
        raise HTTPException(status_code=400, detail="Empty upload")

    source_type = _detect_source_type(file.content_type or "", file.filename or "")
    if source_type in {"IMAGE", "PDF"} and not settings.ALLOW_LEGACY_CUSTOM_QR:
        raise HTTPException(status_code=422, detail="QR/PDF verification is not configured. Upload signed Offline e-KYC ZIP/XML.")
    try:
        validate_source_signature(file_bytes, source_type)
    except ValueError as exc:
        raise HTTPException(status_code=415, detail=str(exc)) from exc
    if source_type == "OFFLINE_EKYC_ZIP" and not password:
        raise HTTPException(status_code=400, detail="Offline e-KYC share code is required")

    try:
        storage_key = storage.save_upload(
            file_bytes,
            file.filename or "aadhaar-document",
            tenant_id=str(tenant.id),
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail="Secure document storage unavailable") from exc

    password_encrypted = encrypt_value(password) if password else None
    request = None
    try:
        request = await repo.create_request(
            {
                "reference_id": reference_id,
                "tenant_id": tenant.id,
                "source_type": source_type,
                "status": "PENDING",
                "purpose": purpose,
                "consent_obtained": True,
                "consent_timestamp": datetime.utcnow(),
                "consent_version": consent_version,
                "biometric_mode": "NONE",
                "biometric_result": "NOT_PERFORMED",
                "document_storage_key": storage_key,
            }
        )
        await repo.create_audit_log(
            {
                "request_id": request.id,
                "event_type": "CONSENT_RECORDED",
                "event_metadata": {
                    "purpose": purpose,
                    "consent_version": consent_version,
                },
            }
        )
        payload = {
                "request_id": str(request.id),
                "tenant_id": str(tenant.id),
                "reference_id": reference_id,
                "storage_key": storage_key,
                "source_type": source_type,
                "password_encrypted": password_encrypted,
                "webhook_url": tenant.webhook_url,
                "webhook_secret": tenant.webhook_secret,
            }
        await persist_local_job(db, payload)
        await db.commit()
    except IntegrityError:
        await db.rollback()
        storage.delete(storage_key)
        existing = await repo.get_request_by_reference(reference_id, tenant.id)
        if existing:
            return {
                "request_id": existing.id,
                "reference_id": existing.reference_id,
                "status": existing.status,
                "verification_outcome": existing.verification_outcome,
                "processing_time_ms": 0,
            }
        raise
    except Exception:
        await db.rollback()
        storage.delete(storage_key)
        raise

    try:
        dispatch(payload)
    except Exception as exc:
        storage.delete(storage_key)
        logger.exception("Queue dispatch failed for %s", request.id)
        await repo.mark_finished(request.id, "FAILED", "QUEUE_ERROR")
        await repo.create_audit_log(
            {
                "request_id": request.id,
                "event_type": "QUEUE_DISPATCH_FAILED",
                "event_metadata": {"error": type(exc).__name__},
            }
        )
        await db.commit()
        raise HTTPException(
            status_code=503,
            detail="Verification queue unavailable; request marked failed",
        ) from exc

    return {
        "request_id": request.id,
        "reference_id": reference_id,
        "status": "PENDING",
        "verification_outcome": None,
        "processing_time_ms": 0,
    }


def _response_from_request(request):
    response = {
        "request_id": request.id,
        "reference_id": request.reference_id,
        "status": request.status,
        "verification_outcome": request.verification_outcome,
        "biometric_mode": request.biometric_mode,
        "biometric_result": request.biometric_result,
        "processing_time_ms": 0,
    }
    if request.result:
        r = request.result
        response.update(
            {
                "qr_valid": r.qr_valid,
                "credential_signature_valid": r.credential_signature_valid,
                "name": r.full_name,
                "dob": r.dob,
                "gender": r.gender,
                "masked_aadhaar": r.masked_uid,
                "address": r.address_json or None,
                "risk_score": r.risk_score or "NOT_APPLICABLE",
                "liveness_result": r.liveness_result,
                "image_quality_score": r.image_quality_score,
                "processing_time_ms": r.processing_time_ms or 0,
                "error_code": r.error_code,
                "error_message": r.error_message,
            }
        )
    return response


@router.get("/verify/{request_id}/status", response_model=VerifyResponseSchema)
async def get_verification_status(
    request_id: uuid.UUID,
    tenant: Tenant = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db),
):
    request = await VerificationRepository(db).get_request_for_tenant(request_id, tenant.id)
    if not request:
        raise HTTPException(status_code=404, detail="Request not found")
    return _response_from_request(request)


@router.get("/verify/{request_id}/result", response_model=VerifyResponseSchema)
async def get_verification_result(
    request_id: uuid.UUID,
    tenant: Tenant = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db),
):
    request = await VerificationRepository(db).get_request_for_tenant(request_id, tenant.id)
    if not request:
        raise HTTPException(status_code=404, detail="Request not found")
    if request.status not in ("COMPLETED", "FAILED"):
        raise HTTPException(status_code=409, detail=f"Verification is {request.status}")
    return _response_from_request(request)
