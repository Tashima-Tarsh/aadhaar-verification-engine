import asyncio
import logging
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.config.settings import settings
from src.db.models import BulkJob, VerificationRequest
from src.db.repositories.verification_repo import VerificationRepository
from src.services.verification_service import VerificationService
from src.utils.storage import StorageManager
from src.workers.celery_app import celery_app

logger = logging.getLogger(__name__)
_HEARTBEAT_FILE = Path(tempfile.gettempdir()) / "worker_healthy"


def _heartbeat_loop():
    while True:
        try:
            _HEARTBEAT_FILE.touch()
        except Exception:
            pass
        time.sleep(15)


threading.Thread(target=_heartbeat_loop, daemon=True).start()


async def _refresh_bulk_progress(session: AsyncSession, request_id: UUID) -> None:
    request = await session.get(VerificationRequest, request_id)
    if not request or not request.bulk_job_id:
        return

    result = await session.execute(
        select(BulkJob).where(BulkJob.id == request.bulk_job_id).with_for_update()
    )
    job = result.scalar_one_or_none()
    if not job:
        return

    completed = await session.scalar(
        select(func.count(VerificationRequest.id)).where(
            VerificationRequest.bulk_job_id == job.id,
            VerificationRequest.status == "COMPLETED",
        )
    )
    failed = await session.scalar(
        select(func.count(VerificationRequest.id)).where(
            VerificationRequest.bulk_job_id == job.id,
            VerificationRequest.status == "FAILED",
        )
    )
    job.completed_count = int(completed or 0)
    job.failed_count = int(failed or 0)

    processed = job.completed_count + job.failed_count
    if processed >= job.total_count:
        job.status = (
            "COMPLETED"
            if job.failed_count == 0
            else "FAILED"
            if job.completed_count == 0
            else "PARTIAL"
        )
        job.completed_at = datetime.utcnow()
    elif processed > 0:
        job.status = "IN_PROGRESS"


@celery_app.task(
    bind=True,
    max_retries=3,
    queue="aadhaar_verification",
    acks_late=True,
)
def process_verification_task(
    self,
    request_id: str,
    tenant_id: str,
    reference_id: str,
    storage_key: str,
    source_type: str,
    password_encrypted: str = None,
    selfie_key: str = None,
    webhook_url: str = None,
    webhook_secret: str = None,
):
    async def _run():
        engine = create_async_engine(settings.DATABASE_URL)
        factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        storage = StorageManager()
        request_uuid = UUID(request_id)
        tenant_uuid = UUID(tenant_id)

        try:
            async with factory() as session:
                repo = VerificationRepository(session)
                existing = await repo.get_request_for_tenant(request_uuid, tenant_uuid)
                if existing is None:
                    raise ValueError("Verification request no longer exists")

                # Celery acks_late can redeliver after a successful commit. Never re-run a
                # terminal identity decision or require a source object that has been deleted.
                if existing.status in {"COMPLETED", "FAILED"}:
                    await _refresh_bulk_progress(session, request_uuid)
                    await session.commit()
                    return {
                        "status": existing.status,
                        "request_id": request_id,
                        "reference_id": reference_id,
                        "verification_outcome": existing.verification_outcome,
                        "idempotent": True,
                    }

                file_bytes = storage.download(storage_key)
                if not file_bytes:
                    raise ValueError(f"File not found in storage: {storage_key}")

                selfie_bytes = storage.download(selfie_key) if selfie_key else None
                password = None
                if password_encrypted:
                    from src.utils.crypto import decrypt_value

                    password = decrypt_value(password_encrypted)

                service = VerificationService(repo)
                result = await service.process_single_verification(
                    request_id=request_uuid,
                    tenant_id=tenant_uuid,
                    reference_id=reference_id,
                    file_bytes=file_bytes,
                    source_type=source_type,
                    password=password,
                    selfie_bytes=selfie_bytes,
                    webhook_url=webhook_url,
                    webhook_secret=webhook_secret,
                )

                await _refresh_bulk_progress(session, request_uuid)

                if settings.DELETE_SOURCE_AFTER_PROCESSING and storage.delete(storage_key):
                    request = await session.get(VerificationRequest, request_uuid)
                    if request:
                        request.document_storage_key = None
                    await repo.create_audit_log(
                        {
                            "request_id": request_uuid,
                            "event_type": "SOURCE_DOCUMENT_DELETED",
                            "event_metadata": {"retained": False},
                        }
                    )

                await session.commit()
                return result
        finally:
            await engine.dispose()

    try:
        return asyncio.run(_run())
    except Exception as exc:
        logger.exception("Task failed for %s", reference_id)
        error_message = str(exc)[:1000]

        if self.request.retries >= self.max_retries:
            async def _mark_failed():
                engine = create_async_engine(settings.DATABASE_URL)
                factory = async_sessionmaker(
                    engine,
                    class_=AsyncSession,
                    expire_on_commit=False,
                )
                try:
                    async with factory() as session:
                        repo = VerificationRepository(session)
                        existing = await repo.get_request_by_id(UUID(request_id))
                        if existing and existing.status not in {"COMPLETED", "FAILED"}:
                            await repo.mark_finished(UUID(request_id), "FAILED", "ERROR")
                            await repo.create_audit_log(
                                {
                                    "request_id": UUID(request_id),
                                    "event_type": "WORKER_RETRIES_EXHAUSTED",
                                    "event_metadata": {"error": error_message},
                                }
                            )
                        await _refresh_bulk_progress(session, UUID(request_id))
                        await session.commit()
                finally:
                    await engine.dispose()

            asyncio.run(_mark_failed())
            raise

        countdown = 2 ** self.request.retries
        raise self.retry(exc=exc, countdown=countdown, max_retries=3)


@celery_app.task(bind=True, max_retries=0, queue="aadhaar_dlq")
def dead_letter_handler(self, original_task_name: str, task_args: dict, error: str):
    logger.error(
        "DLQ: task=%s ref=%s error=%s",
        original_task_name,
        task_args.get("reference_id"),
        error,
    )
