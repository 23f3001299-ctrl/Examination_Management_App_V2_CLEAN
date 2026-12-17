
import os
from celery import Celery
from celery.schedules import crontab

REDIS_HOST = os.environ.get("REDIS_HOST", "localhost")
REDIS_PORT = os.environ.get("REDIS_PORT", "6379")

BROKER_URL = os.environ.get(
    "CELERY_BROKER_URL",
    f"redis://{REDIS_HOST}:{REDIS_PORT}/1"
)

RESULT_BACKEND = os.environ.get(
    "CELERY_RESULT_BACKEND",
    f"redis://{REDIS_HOST}:{REDIS_PORT}/2"
)

celery = Celery(
    "examination_portal",
    broker=BROKER_URL,
    backend=RESULT_BACKEND,
    include=["tasks"]
)

celery.conf.update(
    timezone="Asia/Kolkata",
    enable_utc=True,
    broker_connection_retry_on_startup=True,
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    result_expires=86400,
    task_track_started=True,
    beat_schedule={
        "daily-examination-reminders": {
            "task": "tasks.send_daily_reminders",
            "schedule": crontab(hour=8, minute=0)
        },
        "monthly-examination-report": {
            "task": "tasks.generate_monthly_report",
            "schedule": crontab(day_of_month=1, hour=9, minute=0)
        }
    }
)
