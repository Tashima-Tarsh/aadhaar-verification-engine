from celery import Celery
from kombu import Exchange, Queue

from src.config.settings import settings

celery_app = Celery("aadhaar_workers", broker=settings.REDIS_URL, backend=settings.REDIS_URL)
celery_app.conf.task_routes = {
    "src.workers.tasks.process_verification_task": {"queue": "aadhaar_verification"},
    "src.workers.tasks.dispatch_webhook_task": {"queue": "aadhaar_webhook"},
    "src.workers.tasks.dead_letter_handler": {"queue": "aadhaar_dlq"},
}
celery_app.conf.update(
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    worker_concurrency=settings.CELERY_CONCURRENCY,
    task_soft_time_limit=55,
    task_time_limit=90,
    worker_max_tasks_per_child=100,
    broker_pool_limit=20,
    broker_connection_retry_on_startup=True,
    result_expires=3600,
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="Asia/Kolkata",
    enable_utc=True,
    task_queues=(
        Queue("aadhaar_verification", Exchange("aadhaar_verification"), routing_key="aadhaar_verification"),
        Queue("aadhaar_webhook", Exchange("aadhaar_webhook"), routing_key="aadhaar_webhook"),
        Queue("aadhaar_dlq", Exchange("aadhaar_dlq"), routing_key="aadhaar_dlq"),
    ),
)
