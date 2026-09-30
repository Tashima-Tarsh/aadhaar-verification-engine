import asyncio
import logging
import threading
import time
from pathlib import Path
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.config.settings import settings
from src.workers.celery_app import celery_app

logger = logging.getLogger(__name__)
_HEARTBEAT_FILE = Path("/tmp/worker_healthy")


def _heartbeat_loop():
    while True:
        try:
            _HEARTBEAT_FILE.touch()
        except Exception:
            pass
        time.sleep(15)


threading.Thread(target=_heartbeat_loop, daemon=True).start()


async def _mark_terminal_failure(request_id: UUID, error: str) -> None:
    from src.db.repositories.verification_repo import VerificationRepository

    engine = create_async_engine(settings.DATABASE_URL)
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    try:
        async with factory() as session:
            repo = VerificationRepository(session)
            await repo.save_or_update_result(
                request_id,
                {
                    "error_code": "ERR_WORKER_EXHAUSTED",
                    "error_message": "Verification processing failed after retries",
                },
            )
            await repo.finalize_request(
                request_id,
                status="FAILED",
                credential_status="ERROR",
                trust_level="NONE",
            )
            await repo.create_audit_log(
                {
                    "request_id": request_id,
                    "event_type": "WORKER_RETRIES_EXHAUSTED",
                    "event_metadata": {"error_type": error[:120]},
                }
            )
    finally:
        await engine.dispose()


@celery_app.task(bind=True, max_retries=3, queue="aadhaar_verification", acks_late=True)
def process_verification_task(
    self,
    request_id: str,
    share_code_encrypted: str | None = None,
    webhook_url: str | None = None,
    webhook_secret: str | None = None,
):
    async def _run():
        from src.db.models import VerificationRequest
        from src.db.repositories.verification_repo import VerificationRepository
        from src.services.verification_service import VerificationService
        from src.utils.crypto import decrypt_value
        from src.utils.storage import StorageManager

        req_uuid = UUID(request_id)
        engine = create_async_engine(settings.DATABASE_URL)
        factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        storage = StorageManager()
        storage_key = None
        try:
            async with factory() as session:
                repo = VerificationRepository(session)
                request = await repo.get_request_by_id(req_uuid)
                if request is None:
                    raise ValueError("Verification request not found")
                if request.status in {"COMPLETED", "FAILED"}:
                    return {"request_id": request_id, "status": request.status}
                storage_key = request.storage_key
                if not storage_key:
                    raise ValueError("Verification source object is missing")
                file_bytes = storage.download(storage_key)
                share_code = decrypt_value(share_code_encrypted) if share_code_encrypted else None
                result = await VerificationService(repo).process_existing_verification(
                    req_uuid,
                    file_bytes=file_bytes,
                    source_type=request.source_type,
                    share_code=share_code,
                )

            if webhook_url:
                dispatch_webhook_task.apply_async(
                    kwargs={"url": webhook_url, "payload": result, "secret": webhook_secret},
                    queue="aadhaar_webhook",
                )
            return result
        finally:
            if storage_key and settings.DELETE_SOURCE_AFTER_PROCESSING:
                try:
                    storage.delete(storage_key)
                    async with factory() as session:
                        req = await session.get(VerificationRequest, req_uuid)
                        if req:
                            req.storage_key = None
                            await session.commit()
                except Exception:
                    logger.exception("source_document_cleanup_failed request_id=%s", request_id)
            await engine.dispose()

    try:
        return asyncio.run(_run())
    except Exception as exc:
        logger.exception("verification_task_failed request_id=%s", request_id)
        if self.request.retries >= self.max_retries:
            asyncio.run(_mark_terminal_failure(UUID(request_id), type(exc).__name__))
            dead_letter_handler.apply_async(
                kwargs={"original_task_name": self.name, "request_id": request_id, "error_type": type(exc).__name__},
                queue="aadhaar_dlq",
            )
            raise
        countdown = min(60, 2 ** (self.request.retries + 1))
        raise self.retry(exc=exc, countdown=countdown)


@celery_app.task(bind=True, max_retries=3, queue="aadhaar_webhook")
def dispatch_webhook_task(self, url: str, payload: dict, secret: str | None = None):
    from src.services.webhook_service import WebhookService
    from src.utils.crypto import decrypt_value

    try:
        signing_secret = decrypt_value(secret) if secret else None
        ok = asyncio.run(WebhookService.dispatch(url, payload, secret=signing_secret, max_retries=0))
        if not ok:
            raise RuntimeError("Webhook delivery failed")
        return True
    except Exception as exc:
        if self.request.retries >= self.max_retries:
            logger.error("webhook_delivery_exhausted")
            raise
        raise self.retry(exc=exc, countdown=min(60, 2 ** (self.request.retries + 1)))


@celery_app.task(bind=True, max_retries=0, queue="aadhaar_dlq")
def dead_letter_handler(self, original_task_name: str, request_id: str, error_type: str):
    logger.error("DLQ task=%s request_id=%s error_type=%s", original_task_name, request_id, error_type)
