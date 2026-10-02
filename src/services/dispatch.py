"""Keep single-user jobs in the database; distribute only when configured."""
from uuid import UUID

from src.config.settings import settings
from src.db.models import LocalJob


async def persist_local_job(session, payload):
    if settings.RUNTIME_MODE == 'single':
        session.add(LocalJob(request_id=UUID(payload['request_id']), payload_json=payload))
        await session.flush()


def dispatch(payload):
    if settings.RUNTIME_MODE != 'single':
        from src.workers.tasks import process_verification_task
        process_verification_task.apply_async(kwargs=payload, queue='aadhaar_verification')
