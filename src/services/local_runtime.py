"""Persistent single-process runtime: SQLite queue, restart recovery, encrypted files."""
import asyncio
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timedelta
import logging
import json
import os
from pathlib import Path
from uuid import UUID

from sqlalchemy import func, select, update

from src.config.settings import settings
from src.core.database import engine, async_session_factory
from src.db.models import Base, BulkJob, LocalJob, VerificationRequest, Tenant
from src.db.repositories.verification_repo import VerificationRepository
from src.services.verification_service import VerificationService
from src.utils.crypto import decrypt_value
from src.utils.storage import storage

logger = logging.getLogger(__name__)


def acquire_instance_lock():
    root = Path(settings.LOCAL_DATA_DIR)
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    handle = (root / 'instance.lock').open('a+b')
    try:
        if __import__('os').name == 'nt':
            import msvcrt
            handle.write(b'0')
            handle.flush()
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        raise RuntimeError('This local data directory is already open in another application instance') from None
    return handle


async def refresh_bulk(session, request):
    if not request.bulk_job_id:
        return
    job = await session.get(BulkJob, request.bulk_job_id)
    counts = dict((await session.execute(
        select(VerificationRequest.status, func.count())
        .where(VerificationRequest.bulk_job_id == job.id)
        .group_by(VerificationRequest.status)
    )).all())
    job.completed_count = counts.get('COMPLETED', 0)
    job.failed_count = counts.get('FAILED', 0)
    if job.completed_count + job.failed_count == job.total_count:
        job.status = 'COMPLETED' if not job.failed_count else 'FAILED' if not job.completed_count else 'PARTIAL'
        job.completed_at = datetime.utcnow()
    else:
        job.status = 'IN_PROGRESS'


async def bootstrap_operator():
    from src.core.security import generate_api_key, hash_api_key
    path = Path(settings.LOCAL_DATA_DIR) / 'operator.json'
    async with async_session_factory() as session:
        if path.exists():
            credentials = json.loads(path.read_text())
            tenant = (await session.execute(select(Tenant).where(Tenant.name == credentials['name']))).scalar_one_or_none()
            if tenant is None:
                # Recover a crash after the private credential file was fsynced but before DB commit.
                if await session.scalar(select(func.count(Tenant.id))):
                    raise RuntimeError('Saved operator credentials do not match this database')
                session.add(Tenant(name=credentials['name'], api_key_hash=hash_api_key(credentials['api_key'])))
                await session.commit()
            elif not tenant.is_active or tenant.api_key_hash != hash_api_key(credentials['api_key']):
                raise RuntimeError('Saved operator credentials do not match the database; restore matching data and keys')
        else:
            existing = (await session.execute(select(Tenant).where(Tenant.name == 'Local-Operator'))).scalar_one_or_none()
            if existing:
                raise RuntimeError('The operator credential file is missing; restore it from your private backup')
            credentials = {'name': 'Local-Operator', 'api_key': generate_api_key()}
            # Write the secret before committing the tenant. A failed commit is recoverable below.
            descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(descriptor, 'w') as handle:
                json.dump(credentials, handle, indent=2)
                handle.flush()
                os.fsync(handle.fileno())
            session.add(Tenant(name=credentials['name'], api_key_hash=hash_api_key(credentials['api_key'])))
            try:
                await session.commit()
            except Exception:
                path.unlink(missing_ok=True)
                raise
    print(f'Login name: {credentials["name"]}\nAPI key: {credentials["api_key"]}\n', flush=True)


async def process_one_job():
    async with async_session_factory() as session:
        job = (await session.execute(select(LocalJob).where(
            LocalJob.state == 'QUEUED', LocalJob.available_at <= datetime.utcnow()
        ).order_by(LocalJob.available_at).limit(1))).scalar_one_or_none()
        if job is None:
            return False
        job.state = 'RUNNING'
        job.attempts += 1
        payload = dict(job.payload_json)
        await session.commit()
        repo = VerificationRepository(session)
        request = await repo.get_request_for_tenant(job.request_id, UUID(payload['tenant_id']))
        if request is None:
            job.state = 'DONE'
            job.payload_json = {}
            await session.commit()
            return True
        try:
            if request.status not in {'COMPLETED', 'FAILED'}:
                data = storage.download(payload['storage_key'])
                if not data:
                    raise RuntimeError('Encrypted source document is unavailable')
                password = decrypt_value(payload['password_encrypted']) if payload.get('password_encrypted') else None
                await VerificationService(repo).process_single_verification(
                    request_id=request.id, tenant_id=request.tenant_id,
                    reference_id=request.reference_id, file_bytes=data,
                    source_type=request.source_type, password=password,
                    webhook_url=payload.get('webhook_url'), webhook_secret=payload.get('webhook_secret'),
                )
            if settings.DELETE_SOURCE_AFTER_PROCESSING:
                if not storage.delete(payload['storage_key']):
                    raise RuntimeError('Encrypted source cleanup failed')
                request.document_storage_key = None
            job.state = 'DONE'
            job.payload_json = {}  # remove the encrypted Share Code after completion
            await refresh_bulk(session, request)
            await session.commit()
        except Exception as exc:
            # Do not log document content, passwords, demographics, or exception messages.
            logger.error('Local job %s failed: %s', job.request_id, type(exc).__name__)
            await session.rollback()
            job = await session.get(LocalJob, UUID(payload['request_id']))
            request = await repo.get_request_by_id(job.request_id)
            if job.attempts < 3:
                job.state = 'QUEUED'
                job.available_at = datetime.utcnow() + timedelta(seconds=2 ** job.attempts)
            else:
                if request.status not in {'COMPLETED', 'FAILED'}:
                    await repo.save_result({'request_id': request.id, 'error_code': 'ERR_LOCAL_PROCESSING',
                                            'error_message': 'Local document processing failed after three attempts'})
                    await repo.mark_finished(request.id, 'FAILED', 'ERROR')
                if settings.DELETE_SOURCE_AFTER_PROCESSING and storage.delete(payload['storage_key']):
                    request.document_storage_key = None
                job.state = 'DONE'
                job.payload_json = {}
                await refresh_bulk(session, request)
            await session.commit()
    return True


async def worker_loop():
    while True:
        try:
            found = await process_one_job()
        except Exception as exc:
            logger.error('Local queue unavailable: %s', type(exc).__name__)
            found = False
        await asyncio.sleep(0.05 if found else 0.5)


@asynccontextmanager
async def local_lifespan(app):
    lock = acquire_instance_lock()
    task = None
    try:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        await bootstrap_operator()
        # Only the instance holding the data-directory lock can recover interrupted jobs.
        async with async_session_factory() as session:
            await session.execute(update(LocalJob).where(LocalJob.state == 'RUNNING').values(state='QUEUED'))
            await session.commit()
        task = asyncio.create_task(worker_loop(), name='local-verification-worker')
        app.state.local_worker = task
        yield
    finally:
        if task is not None:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        await engine.dispose()
        lock.close()
