from __future__ import annotations

from zoneinfo import ZoneInfo

import structlog
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from telegram.ext import Application

from app.config import settings
from app.scheduler.jobs import morning_digest_job, reminder_poll_job

log = structlog.get_logger()


def build_scheduler(tg_app: Application) -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler(timezone=ZoneInfo(settings.app_tz))

    scheduler.add_job(
        morning_digest_job,
        "cron",
        hour=settings.digest_cron_hour,
        minute=settings.digest_cron_minute,
        kwargs={"tg_app": tg_app},
        id="morning_digest",
        replace_existing=True,
        misfire_grace_time=600,
    )

    scheduler.add_job(
        reminder_poll_job,
        "interval",
        minutes=max(1, settings.reminder_poll_minutes),
        kwargs={"tg_app": tg_app},
        id="reminder_poll",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )

    log.info(
        "scheduler_built",
        digest=f"{settings.digest_cron_hour:02d}:{settings.digest_cron_minute:02d}",
        poll_min=settings.reminder_poll_minutes,
    )
    return scheduler
