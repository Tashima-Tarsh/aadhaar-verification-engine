import logging
import uuid
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.v1.dependencies.auth import get_current_tenant
from src.api.v1.schemas.verify import BulkStatusSchema, BulkSubmitResponseSchema
from src.config.settings import settings
from src.core.database import get_db
from src.db.models import BulkJob, Tenant, VerificationRequest
from src.db.repositories.verification_repo import VerificationRepository
from src.utils.crypto import encrypt_value
from src.utils.storage import storage
from src.utils.uploads import UploadLimitExceeded, read_upload_limited, validate_source_signature
from src.services.dispatch import dispatch, persist_local_job

logger = logging.getLogger(__name__)
router = APIRouter()


def _source_type(file: UploadFile) -> str:
    fn = (file.filename or "").lower()
    ct = (file.content_type or "").lower()
    if fn.endswith(".zip") or "zip" in ct:
        return "OFFLINE_EKYC_ZIP"
    if fn.endswith(".xml") or "xml" in ct:
        return "OFFLINE_EKYC_XML"
    if fn.endswith(".pdf") or "pdf" in ct:
        return "PDF"
    if ct.startswith("image/") or fn.endswith((".jpg", ".jpeg", ".png", ".webp")):
        return "IMAGE"
    raise HTTPException(status_code=415, detail=f"Unsupported file type: {file.filename}")


@router.post("/batch", response_model=BulkSubmitResponseSchema, status_code=status.HTTP_202_ACCEPTED)
async def submit_bulk(
    files: List[UploadFile] = File(...),
    password: Optional[str] = Form(None),
    webhook_url: Optional[str] = Form(None),
    consent_obtained: bool = Form(...),
    consent_version: str = Form("identity-verification-v1", max_length=32),
    purpose: str = Form("IDENTITY_VERIFICATION", max_length=64),
    tenant: Tenant = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db),
):
    if not consent_obtained:
        raise HTTPException(status_code=400, detail="Explicit subject consent is required")
    if not files or len(files) > settings.MAX_BULK_FILES:
        raise HTTPException(
            status_code=400,
            detail=f"Batch must contain 1-{settings.MAX_BULK_FILES} files",
        )

    password_encrypted = encrypt_value(password) if password else None
    effective_webhook = webhook_url or tenant.webhook_url
    bulk_job = BulkJob(
        tenant_id=tenant.id,
        status="QUEUED",
        total_count=len(files),
        webhook_url=effective_webhook,
    )
    db.add(bulk_job)
    await db.flush()

    repo = VerificationRepository(db)
    queued = []
    total_bytes = 0
    per_file_max = settings.MAX_SINGLE_UPLOAD_MB * 1024 * 1024
    batch_max = settings.MAX_BULK_UPLOAD_MB * 1024 * 1024

    saved_keys = []
    try:
        for file in files:
            try:
                raw = await read_upload_limited(file, per_file_max)
            except UploadLimitExceeded as exc:
                raise HTTPException(status_code=413, detail=f"File too large: {file.filename}") from exc
            if not raw:
                raise HTTPException(status_code=400, detail=f"Empty file: {file.filename}")

            total_bytes += len(raw)
            if total_bytes > batch_max:
                raise HTTPException(status_code=413, detail="Batch upload size limit exceeded")

            source_type = _source_type(file)
            if source_type in {"IMAGE", "PDF"} and not settings.ALLOW_LEGACY_CUSTOM_QR:
                raise HTTPException(status_code=422, detail="QR/PDF verification is not configured. Upload signed Offline e-KYC ZIP/XML.")
            try:
                validate_source_signature(raw, source_type)
            except ValueError as exc:
                raise HTTPException(status_code=415, detail=f"{file.filename}: {exc}") from exc
            if source_type == "OFFLINE_EKYC_ZIP" and not password:
                raise HTTPException(status_code=400, detail="Share code is required for e-KYC ZIP")

            storage_key = storage.save_upload(
                raw,
                file.filename or "aadhaar-document",
                tenant_id=str(tenant.id),
            )
            saved_keys.append(storage_key)
            reference_id = f"bulk-{bulk_job.id}-{uuid.uuid4().hex[:12]}"

            request = await repo.create_request(
                {
                    "reference_id": reference_id,
                    "tenant_id": tenant.id,
                    "bulk_job_id": bulk_job.id,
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
            payload = {
                        "request_id": str(request.id),
                        "tenant_id": str(tenant.id),
                        "reference_id": request.reference_id,
                        "storage_key": storage_key,
                        "source_type": source_type,
                        "password_encrypted": password_encrypted,
                        "webhook_url": effective_webhook,
                        "webhook_secret": tenant.webhook_secret,
                    }
            await persist_local_job(db, payload)
            queued.append((request, payload))

        await db.commit()
    except Exception as exc:
        await db.rollback()
        for key in saved_keys:
            storage.delete(key)
        if isinstance(exc, RuntimeError):
            raise HTTPException(status_code=503, detail="Secure document storage unavailable") from exc
        raise

    dispatched = 0
    for request, payload in queued:
        try:
            dispatch(payload)
            dispatched += 1
        except Exception:
            storage.delete(payload["storage_key"])
            logger.exception("Failed to queue batch request %s", request.id)
            request.status = "FAILED"
            request.verification_outcome = "QUEUE_ERROR"
            bulk_job.failed_count += 1

    if dispatched == 0:
        bulk_job.status = "FAILED"
        bulk_job.completed_at = datetime.utcnow()
    elif dispatched < len(queued):
        bulk_job.status = "IN_PROGRESS"
    await db.commit()

    return {
        "job_id": bulk_job.id,
        "status": bulk_job.status,
        "total_count": len(files),
        "message": f"{dispatched}/{len(files)} documents queued",
    }


@router.get("/batch/{job_id}/status", response_model=BulkStatusSchema)
async def get_batch_status(
    job_id: uuid.UUID,
    tenant: Tenant = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(BulkJob).where(BulkJob.id == job_id, BulkJob.tenant_id == tenant.id)
    )
    job = result.scalar_one_or_none()
    if not job:
        raise HTTPException(status_code=404, detail="Batch job not found")
    return {
        "job_id": job.id,
        "status": job.status,
        "total_count": job.total_count,
        "completed_count": job.completed_count,
        "failed_count": job.failed_count,
        "created_at": job.created_at.isoformat(),
        "completed_at": job.completed_at.isoformat() if job.completed_at else None,
    }


@router.get("/batch/{job_id}/results")
async def get_batch_results(
    job_id: uuid.UUID,
    page: int = 1,
    page_size: int = 50,
    tenant: Tenant = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db),
):
    if page < 1 or page_size < 1 or page_size > 100:
        raise HTTPException(status_code=400, detail="Invalid pagination")

    result = await db.execute(
        select(BulkJob).where(BulkJob.id == job_id, BulkJob.tenant_id == tenant.id)
    )
    job = result.scalar_one_or_none()
    if not job:
        raise HTTPException(status_code=404, detail="Batch job not found")

    result = await db.execute(
        select(VerificationRequest)
        .options(selectinload(VerificationRequest.result))
        .order_by(VerificationRequest.created_at, VerificationRequest.id)
        .where(
            VerificationRequest.bulk_job_id == job_id,
            VerificationRequest.tenant_id == tenant.id,
        )
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    requests = result.scalars().all()

    return {
        "job_id": str(job_id),
        "page": page,
        "page_size": page_size,
        "total": job.total_count,
        "results": [
            {
                "request_id": str(req.id),
                "reference_id": req.reference_id,
                "status": req.status,
                "verification_outcome": req.verification_outcome,
                "qr_valid": req.result.qr_valid if req.result else None,
                "name": req.result.full_name if req.result else None,
                "risk_score": req.result.risk_score if req.result else None,
                "error_code": req.result.error_code if req.result else None,
            }
            for req in requests
        ],
    }
