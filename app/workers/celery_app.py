from celery import Celery
from celery.schedules import crontab

from app.config import settings

celery_app = Celery(
    "ats",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=["app.workers.tasks"],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    task_track_started=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    beat_schedule={
        "daily-golden-regression": {
            "task": "run_golden_regression",
            "schedule": crontab(hour=2, minute=0),  # 2am UTC daily
        }
    },
)
