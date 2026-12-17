"""Celery application configured with Redis broker/backend and crash-safe startup reconciliation."""

from celery import Celery
from celery.signals import worker_ready

from app.core.config import get_settings

settings = get_settings()

celery_app = Celery(
    "agentflow",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
    include=["app.workers.tasks"],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_time_limit=1800,
    task_soft_time_limit=1500,
    beat_schedule={
        "poll-due-schedules-every-minute": {
            "task": "agentflow.poll_due_schedules",
            "schedule": 60.0,
        }
    },
)


@worker_ready.connect
def on_worker_ready(**kwargs) -> None:
    """Reconcile any executions left in 'running' state prior to a worker restart."""
    from app.db.session import SessionLocal
    from app.workflows.executor import reconcile_interrupted_executions

    with SessionLocal() as db:
        reconcile_interrupted_executions(db)
