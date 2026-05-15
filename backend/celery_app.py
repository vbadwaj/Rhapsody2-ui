from pathlib import Path
from dotenv import load_dotenv

                                                                                 
                                 
_project_root = Path(__file__).resolve().parent.parent
load_dotenv(_project_root / ".env")
load_dotenv(_project_root / ".env.backend")

from celery import Celery
from celery.schedules import crontab
from config import config


def _crontab_from_str(expr: str) -> crontab:
    """Parse a standard 5-field cron string into a celery.schedules.crontab.

    Falls back to ``minute=0`` (every hour) on parse errors so dispatch never
    silently dies because of a typo in the env var.
    """
    parts = (expr or "").split()
    if len(parts) != 5:
        return crontab(minute=0)
    minute, hour, day_of_month, month_of_year, day_of_week = parts
    try:
        return crontab(
            minute=minute,
            hour=hour,
            day_of_month=day_of_month,
            month_of_year=month_of_year,
            day_of_week=day_of_week,
        )
    except Exception:
        return crontab(minute=0)


celery = Celery(
    "sat_mutagen",
    broker=config.REDIS_URL,
    backend=config.REDIS_URL,
    include=["tasks"],
)

celery.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
                               
    result_expires=86400,
                                                                                    
    worker_concurrency=config.DIAMOND_MAX_CONCURRENT,
                                                                                      
    worker_prefetch_multiplier=config.CELERY_PREFETCH_MULTIPLIER,
    worker_max_tasks_per_child=config.CELERY_WORKER_MAX_TASKS_PER_CHILD,
)

                                                                               
                                                                            
                                                                            
                                                                       
if config.DIAMOND_BATCH_ENABLED:
    celery.conf.beat_schedule = {
        "diamond-batch-dispatch": {
            "task": "tasks.diamond_batch_dispatch",
            "schedule": _crontab_from_str(config.DIAMOND_BATCH_CRON),
        },
        "diamond-batch-cleanup": {
            "task": "tasks.diamond_batch_cleanup",
            "schedule": _crontab_from_str(config.DIAMOND_BATCH_CLEANUP_CRON),
        },
    }
