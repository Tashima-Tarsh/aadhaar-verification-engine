import datetime
import uuid
from typing import List

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.v1.dependencies.auth import get_current_tenant
from src.api.v1.routes.verify import detect_source_type
from src.api.v1.schemas.verify import BulkStatusSchema, BulkSubmitResponseSchema
from src.config.settings import settings
from src.core.database import get_db
from src.db.models import BulkJob, Tenant, VerificationRequest
from src.db.repositories.verification_repo import VerificationRepository
from src.services.webhook_service import UnsafeWebhookURL, validate_webhook_url
from src.utils.crypto import encrypt_value
from src.utils.storage import storage
from src.workers.tasks import process_verification_task

router = APIRouter()


@router.post("/batch", response_model=BulkSubmitResponseSchema, status_code=status.HTTP_202_ACCEPTED)
async def submit_bulk(
    files: List[UploadFile] = File(...),
    consent_confirmed: bool = Form(...),
    share_code: str | None = Form(None),
    webhook_url: str | None = Form(None),
    tenant: Tenant = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db),
):
    if not consent_confirmed:
        raise HTTPException(status_code=422, detail="Explicit Aadhaar-holder consent is required")
    if not files or len(files) > settings.MAX_BULK_FILES:
        raise HTTPException(status_code=400, detail=f"Batch must contain 1-{settings.MAX_BULK_FILES} files")
    effective_webhook = webhook_url or tenant.webhook_url
    if effective_webhook:
        try:
            validate_webhook_url(effective_webhook)
        except UnsafeWebhookURL as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    payloads: list[tuple[UploadFile, bytes, str]] = []
    total_bytes = 0
    for item in files:
        raw = await item.read(settings.MAX_SINGLE_UPLOAD_MB * 1024 * 1024 + 1)
        if len(raw) > settings.MAX_SINGLE_UPLOAD_MB * 1024 * 1024:
            raise HTTPException(status_code=413, detail=f"{item.filename}: file exceeds size limit")
        total_bytes += len(raw)
        if total_bytes > settings.MAX_BULK_UPLOAD_MB * 1024 * 1024:
            raise HTTPException(status_code=413, detail="Batch exceeds configured total upload limit")
        source_type = detect_source_type(raw, item.filename or "")
        if source_type == "OFFLINE_EKYC_ZIP" and not share_code:
            raise HTTPException(status_code=422, detail="A share code is required for ZIP batch uploads")
        payloads.append((item, raw, source_type))

    job = BulkJob(tenant_id=tenant.id, status="QUEUED", total_count=len(payloads), webhook_url=effective_webhook)
    db.add(job)
    await db.commit()
    await db.refresh(job)

    repo = VerificationRepository(db)
    encrypted_share_code = encrypt_value(share_code) if share_code else None
    for item, raw, source_type in payloads:
        storage_key = storage.save_upload(raw, item.filename or "offline-ekyc", str(tenant.id))
        request, _ = await repo.create_request(
            {
                "reference_id": f"bulk-{job.id}-{uuid.uuid4().hex[:12]}",
                "tenant_id": tenant.id,
                "bulk_job_id": job.id,
                "source_type": source_type,
                "storage_key": storage_key,
                "status": "PENDING",
                "credential_status": "NOT_VERIFIED",
                "trust_level": "NONE",
                "consent_purpose": "HOTEL_CHECKIN",
                "consent_text_version": "v1",
                "consent_given_at": datetime.datetime.now(datetime.timezone.utc),
            }
        )
        try:
            process_verification_task.apply_async(
                kwargs={
                    "request_id": str(request.id),
                    "share_code_encrypted": encrypted_share_code,
                    "webhook_url": effective_webhook,
                    "webhook_secret": tenant.webhook_secret,
                },
                queue="aadhaar_verification",
            )
        except Exception:
            await repo.finalize_request(request.id, status="FAILED", credential_status="ERROR", trust_level="NONE")

    return {
        "job_id": job.id,
        "status": job.status,
        "total_count": job.total_count,
        "message": f"{job.total_count} documents accepted for verification",
    }


@router.get("/batch/{job_id}/status", response_model=BulkStatusSchema)
async def get_batch_status(
    job_id: uuid.UUID,
    tenant: Tenant = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db),
):
    job = await db.scalar(select(BulkJob).where(BulkJob.id == job_id, BulkJob.tenant_id == tenant.id))
    if job is None:
        raise HTTPException(status_code=404, detail="Batch job not found")
    await VerificationRepository(db).refresh_bulk_job(job.id)
    await db.refresh(job)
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
    page = max(1, page)
    page_size = min(max(1, page_size), 100)
    job = await db.scalar(select(BulkJob).where(BulkJob.id == job_id, BulkJob.tenant_id == tenant.id))
    if job is None:
        raise HTTPException(status_code=404, detail="Batch job not found")
    result = await db.execute(
        select(VerificationRequest)
        .where(VerificationRequest.bulk_job_id == job_id, VerificationRequest.tenant_id == tenant.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return {
        "job_id": str(job.id),
        "page": page,
        "page_size": page_size,
        "total": job.total_count,
        "results": [
            {
                "request_id": str(req.id),
                "reference_id": req.reference_id,
                "status": req.status,
                "credential_status": req.credential_status,
                "trust_level": req.trust_level,
            }
            for req in result.scalars().all()
        ],
    }
