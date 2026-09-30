from typing import Optional
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.db.models import AuditLog, BiometricAuthAttempt, BulkJob, VerificationRequest, VerificationResult, utcnow


class VerificationRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create_request(self, request_data: dict) -> tuple[VerificationRequest, bool]:
        request = VerificationRequest(**request_data)
        self.session.add(request)
        try:
            await self.session.commit()
            await self.session.refresh(request)
            return request, True
        except IntegrityError:
            await self.session.rollback()
            existing = await self.get_request_by_reference(request_data["reference_id"], request_data["tenant_id"])
            if existing is None:
                raise
            return existing, False

    async def get_request_by_id(self, request_id: UUID, tenant_id: UUID | None = None) -> Optional[VerificationRequest]:
        stmt = select(VerificationRequest).options(
            selectinload(VerificationRequest.result),
            selectinload(VerificationRequest.biometric_attempts),
        ).where(VerificationRequest.id == request_id)
        if tenant_id is not None:
            stmt = stmt.where(VerificationRequest.tenant_id == tenant_id)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_request_by_reference(self, reference_id: str, tenant_id: UUID) -> Optional[VerificationRequest]:
        return (await self.session.execute(
            select(VerificationRequest).options(selectinload(VerificationRequest.result)).where(
                VerificationRequest.reference_id == reference_id,
                VerificationRequest.tenant_id == tenant_id,
            )
        )).scalar_one_or_none()

    async def claim_request(self, request_id: UUID) -> Optional[VerificationRequest]:
        request = (await self.session.execute(
            select(VerificationRequest).where(VerificationRequest.id == request_id).with_for_update()
        )).scalar_one_or_none()
        if request is None or request.status in {"COMPLETED", "FAILED"}:
            return request
        request.status = "PROCESSING"
        request.started_at = request.started_at or utcnow()
        await self.session.commit()
        await self.session.refresh(request)
        return request

    async def finalize_request(self, request_id: UUID, *, status: str, credential_status: str, trust_level: str | None = None) -> None:
        request = await self.get_request_by_id(request_id)
        if request is None:
            return
        request.status = status
        request.credential_status = credential_status
        if trust_level is not None:
            request.trust_level = trust_level
        request.completed_at = utcnow()
        await self.session.commit()
        if request.bulk_job_id:
            await self.refresh_bulk_job(request.bulk_job_id)

    async def save_or_update_result(self, request_id: UUID, result_data: dict) -> VerificationResult:
        result = await self.session.scalar(select(VerificationResult).where(VerificationResult.request_id == request_id))
        if result:
            for key, value in result_data.items():
                setattr(result, key, value)
        else:
            result = VerificationResult(request_id=request_id, **result_data)
            self.session.add(result)
        await self.session.commit()
        await self.session.refresh(result)
        return result

    async def refresh_bulk_job(self, bulk_job_id: UUID) -> None:
        job = await self.session.get(BulkJob, bulk_job_id)
        if job is None:
            return
        rows = await self.session.execute(
            select(VerificationRequest.status, func.count(VerificationRequest.id))
            .where(VerificationRequest.bulk_job_id == bulk_job_id).group_by(VerificationRequest.status)
        )
        counts = dict(rows.all())
        completed = int(counts.get("COMPLETED", 0))
        failed = int(counts.get("FAILED", 0))
        processing = int(counts.get("PROCESSING", 0))
        job.completed_count = completed
        job.failed_count = failed
        done = completed + failed
        if done >= job.total_count:
            job.status = "COMPLETED" if failed == 0 else ("FAILED" if completed == 0 else "PARTIAL")
            job.completed_at = utcnow()
        elif processing or done:
            job.status = "IN_PROGRESS"
        else:
            job.status = "QUEUED"
        await self.session.commit()

    async def create_audit_log(self, log_data: dict) -> AuditLog:
        log = AuditLog(**log_data)
        self.session.add(log)
        await self.session.commit()
        return log

    async def create_biometric_attempt(self, request_id: UUID, mode: str, transaction_id: str) -> BiometricAuthAttempt:
        attempt = BiometricAuthAttempt(request_id=request_id, mode=mode, transaction_id=transaction_id, status="PENDING")
        self.session.add(attempt)
        await self.session.commit()
        await self.session.refresh(attempt)
        return attempt

    async def complete_biometric_attempt(self, attempt_id: UUID, *, status: str, response_code: str | None = None, error_code: str | None = None, error_message: str | None = None) -> BiometricAuthAttempt:
        attempt = await self.session.get(BiometricAuthAttempt, attempt_id)
        if attempt is None:
            raise ValueError("Biometric attempt not found")
        attempt.status = status
        attempt.response_code = response_code
        attempt.error_code = error_code
        attempt.error_message = error_message
        attempt.completed_at = utcnow()
        await self.session.commit()
        await self.session.refresh(attempt)
        return attempt

    async def set_identity_authenticated(self, request_id: UUID) -> None:
        request = await self.get_request_by_id(request_id)
        if request is not None:
            request.trust_level = "IDENTITY_AUTHENTICATED"
            await self.session.commit()
