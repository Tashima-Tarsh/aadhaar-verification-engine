from datetime import datetime
from typing import Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.db.models import AuditLog, VerificationRequest, VerificationResult


class VerificationRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create_request(self, request_data: dict) -> VerificationRequest:
        request = VerificationRequest(**request_data)
        self.session.add(request)
        await self.session.flush()
        await self.session.refresh(request)
        return request

    async def get_request_by_id(self, request_id: UUID) -> Optional[VerificationRequest]:
        result = await self.session.execute(
            select(VerificationRequest)
            .options(selectinload(VerificationRequest.result))
            .where(VerificationRequest.id == request_id)
        )
        return result.scalar_one_or_none()

    async def get_request_for_tenant(
        self, request_id: UUID, tenant_id: UUID
    ) -> Optional[VerificationRequest]:
        result = await self.session.execute(
            select(VerificationRequest)
            .options(selectinload(VerificationRequest.result))
            .where(
                VerificationRequest.id == request_id,
                VerificationRequest.tenant_id == tenant_id,
            )
        )
        return result.scalar_one_or_none()

    async def get_request_by_reference(
        self, reference_id: str, tenant_id: UUID
    ) -> Optional[VerificationRequest]:
        result = await self.session.execute(
            select(VerificationRequest)
            .options(selectinload(VerificationRequest.result))
            .where(
                VerificationRequest.reference_id == reference_id,
                VerificationRequest.tenant_id == tenant_id,
            )
        )
        return result.scalar_one_or_none()

    async def mark_processing(self, request_id: UUID) -> None:
        request = await self.get_request_by_id(request_id)
        if request:
            request.status = "PROCESSING"
            request.started_at = datetime.utcnow()
            await self.session.flush()

    async def mark_finished(
        self, request_id: UUID, status: str, verification_outcome: Optional[str] = None
    ) -> None:
        request = await self.get_request_by_id(request_id)
        if request:
            request.status = status
            request.verification_outcome = verification_outcome
            request.completed_at = datetime.utcnow()
            await self.session.flush()

    async def save_result(self, result_data: dict) -> VerificationResult:
        request_id = result_data["request_id"]
        existing = await self.session.execute(
            select(VerificationResult).where(VerificationResult.request_id == request_id)
        )
        result = existing.scalar_one_or_none()
        if result:
            for key, value in result_data.items():
                if key != "request_id":
                    setattr(result, key, value)
        else:
            result = VerificationResult(**result_data)
            self.session.add(result)
        await self.session.flush()
        await self.session.refresh(result)
        return result

    async def create_audit_log(self, log_data: dict) -> AuditLog:
        log = AuditLog(**log_data)
        self.session.add(log)
        await self.session.flush()
        return log
