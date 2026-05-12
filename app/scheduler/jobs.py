from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import structlog
from sqlalchemy import select
from telegram.ext import Application

from app.config import settings
from app.db.models import Reminder, Task
from app.db.session import SessionLocal
from app.scheduler import cooldown
from app.services.digest import build_digest_text

log = structlog.get_logger()


async def send_dm(tg_app: Application, text: str) -> bool:
    """Gửi DM tới owner. Trả True nếu gửi thành công."""

    chat_id = settings.owner_chat_id
    if chat_id is None:
        log.warning("owner_chat_id_missing — skip send")
        return False
    try:
        await tg_app.bot.send_message(chat_id=chat_id, text=text)
        return True
    except Exception as e:
        log.exception("send_dm_failed", error=str(e))
        return False


async def morning_digest_job(tg_app: Application) -> None:
    """Cron mỗi sáng — build digest + DM owner. Dedupe theo ngày."""

    today_key = f"digest:{datetime.now(ZoneInfo(settings.app_tz)).date().isoformat()}"
    if cooldown.is_cooling(today_key):
        log.info("digest_already_sent_today", key=today_key)
        return

    async with SessionLocal() as session:
        text = await build_digest_text(session)

    sent = await send_dm(tg_app, f"Chào buổi sáng!\n\n{text}")
    if sent:
        cooldown.mark(today_key, ttl_sec=22 * 3600)
        log.info("digest_sent", key=today_key)


async def reminder_poll_job(tg_app: Application) -> None:
    """Quét reminder đến hạn → fire → mark fired_at."""

    now = datetime.now(timezone.utc)
    async with SessionLocal() as session:
        stmt = (
            select(Reminder, Task)
            .join(Task, Reminder.task_id == Task.id)
            .where(Reminder.fired_at.is_(None))
            .where(Reminder.fire_at <= now)
            .limit(20)
        )
        result = await session.execute(stmt)
        rows = result.all()

        for reminder, task in rows:
            local_dl = ""
            if task.deadline:
                local_dl = task.deadline.astimezone(ZoneInfo(settings.app_tz)).strftime(
                    " (hạn %d/%m %H:%M)"
                )
            msg = reminder.message or f"Nhắc bạn: task #{task.id} — {task.title}{local_dl}"
            ok = await send_dm(tg_app, msg)
            if ok:
                reminder.fired_at = now
                await session.commit()
                cooldown.mark(f"reminded:{task.id}", ttl_sec=24 * 3600)
                log.info("reminder_fired", reminder_id=reminder.id, task_id=task.id)
            else:
                # Không mark fired — sẽ retry lần poll sau
                break
