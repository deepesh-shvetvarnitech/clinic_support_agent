from celery import Celery
from celery.schedules import crontab

from app.core.config import settings

celery_app = Celery(
    "clinic_support_agent",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=[
        "app.tasks.email_tasks",
        "app.tasks.email_outbox_tasks",
        "app.tasks.knowledge_tasks",
        "app.tasks.conversation_tasks",
        "app.tasks.customer_memory_tasks",
    ],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="Asia/Kolkata",
    enable_utc=True,
    task_track_started=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    beat_schedule={
        "process-transactional-email-outbox": {
            "task": ("app.tasks.email_outbox_tasks.process_email_outbox_task"),
            "schedule": crontab(minute="*"),
        },
        "daily-expired-customer-memory-cleanup": {
            "task": ("app.tasks.customer_memory_tasks.cleanup_expired_memories_task"),
            "schedule": crontab(hour=2, minute=0),
        },
    },
)
