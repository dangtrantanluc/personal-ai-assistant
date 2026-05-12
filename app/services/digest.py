from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import case, nulls_last, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db.models import Task

_PRIORITY_LABEL = {"high": "HIGH", "med": "MED ", "low": "LOW "}


def _fmt_line(t: Task) -> str:
    prio = _PRIORITY_LABEL.get(t.priority, "MED ")
    parts = [f"  #{t.id} [{prio}] {t.title}"]
    if t.deadline:
        local = t.deadline.astimezone(ZoneInfo(settings.app_tz))
        parts.append(f"(hạn {local.strftime('%d/%m %H:%M')})")
    if t.project:
        parts.append(f"[{t.project}]")
    return " ".join(parts)


def _priority_rank():
    return case({"high": 0, "med": 1, "low": 2}, value=Task.priority, else_=3)


async def _query_tasks(
    session: AsyncSession,
    *,
    where_clause,
    limit: int = 30,
) -> list[Task]:
    stmt = (
        select(Task)
        .where(Task.status != "done")
        .where(where_clause)
        .order_by(_priority_rank(), nulls_last(Task.deadline.asc()))
        .limit(limit)
    )
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def get_overdue(session: AsyncSession, *, now: datetime) -> list[Task]:
    return await _query_tasks(session, where_clause=Task.deadline < now)


async def get_today(session: AsyncSession, *, now: datetime) -> list[Task]:
    tz = ZoneInfo(settings.app_tz)
    today = now.astimezone(tz).date()
    start = datetime.combine(today, datetime.min.time(), tzinfo=tz)
    end = start + timedelta(days=1)
    return await _query_tasks(
        session,
        where_clause=(Task.deadline >= start) & (Task.deadline < end),
    )


async def get_upcoming(session: AsyncSession, *, now: datetime, days: int = 3) -> list[Task]:
    tz = ZoneInfo(settings.app_tz)
    today = now.astimezone(tz).date()
    start = datetime.combine(today + timedelta(days=1), datetime.min.time(), tzinfo=tz)
    end = start + timedelta(days=days)
    return await _query_tasks(
        session,
        where_clause=(Task.deadline >= start) & (Task.deadline < end),
    )


async def build_digest_text(session: AsyncSession, *, now: datetime | None = None) -> str:
    """Build text digest cho cron sáng + slash /digest."""

    tz = ZoneInfo(settings.app_tz)
    if now is None:
        now = datetime.now(tz)

    overdue = await get_overdue(session, now=now)
    today = await get_today(session, now=now)
    upcoming = await get_upcoming(session, now=now, days=3)

    lines: list[str] = [f"Tổng kết hôm nay ({now.astimezone(tz).strftime('%A %d/%m/%Y')}):"]

    if not (overdue or today or upcoming):
        lines.append("")
        lines.append("Bạn không có task nào đang mở. Tận hưởng buổi sáng nhé.")
        return "\n".join(lines)

    if overdue:
        lines.append("")
        lines.append(f"Quá hạn ({len(overdue)}):")
        lines.extend(_fmt_line(t) for t in overdue)

    if today:
        lines.append("")
        lines.append(f"Hôm nay ({len(today)}):")
        lines.extend(_fmt_line(t) for t in today)

    if upcoming:
        lines.append("")
        lines.append(f"Sắp tới 3 ngày ({len(upcoming)}):")
        lines.extend(_fmt_line(t) for t in upcoming)

    return "\n".join(lines)


async def build_overdue_text(session: AsyncSession) -> str:
    now = datetime.now(ZoneInfo(settings.app_tz))
    tasks = await get_overdue(session, now=now)
    if not tasks:
        return "Không có task nào quá hạn. Yên tâm."
    return f"Quá hạn ({len(tasks)}):\n" + "\n".join(_fmt_line(t) for t in tasks)


async def build_today_text(session: AsyncSession) -> str:
    now = datetime.now(ZoneInfo(settings.app_tz))
    tasks = await get_today(session, now=now)
    if not tasks:
        return "Hôm nay không có task có deadline."
    return f"Hôm nay ({len(tasks)}):\n" + "\n".join(_fmt_line(t) for t in tasks)
