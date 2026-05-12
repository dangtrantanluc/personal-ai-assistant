from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AuditLog, Memory, Task
from app.db.session import get_session
from app.scheduler.jobs import morning_digest_job, reminder_poll_job

router = APIRouter(prefix="/api", tags=["inspect"])


@router.get("/tasks")
async def list_tasks(
    status: str | None = Query(None),
    limit: int = Query(20, ge=1, le=100),
    session: AsyncSession = Depends(get_session),
) -> dict:
    stmt = select(Task).order_by(Task.id.desc()).limit(limit)
    if status:
        stmt = stmt.where(Task.status == status)
    result = await session.execute(stmt)
    return {"tasks": [t.model_dump() for t in result.scalars().all()]}


@router.get("/audit")
async def list_audit(
    tool: str | None = Query(None),
    limit: int = Query(20, ge=1, le=100),
    session: AsyncSession = Depends(get_session),
) -> dict:
    stmt = select(AuditLog).order_by(AuditLog.id.desc()).limit(limit)
    if tool:
        stmt = stmt.where(AuditLog.tool == tool)
    result = await session.execute(stmt)
    return {"entries": [a.model_dump() for a in result.scalars().all()]}


class TaskPatch(BaseModel):
    status: str | None = None
    priority: str | None = None
    deadline: str | None = None
    title: str | None = None
    description: str | None = None
    project: str | None = None


@router.patch("/tasks/{task_id}")
async def update_task(
    task_id: int,
    payload: TaskPatch,
    session: AsyncSession = Depends(get_session),
) -> dict:
    task = await session.get(Task, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="task not found")

    if payload.status is not None:
        if payload.status not in {"todo", "doing", "done"}:
            raise HTTPException(status_code=400, detail="invalid status")
        task.status = payload.status
        task.completed_at = datetime.now(timezone.utc) if payload.status == "done" else None
    if payload.priority is not None:
        if payload.priority not in {"low", "med", "high"}:
            raise HTTPException(status_code=400, detail="invalid priority")
        task.priority = payload.priority
    if payload.deadline is not None:
        try:
            task.deadline = (
                datetime.fromisoformat(payload.deadline.replace("Z", "+00:00"))
                if payload.deadline
                else None
            )
        except ValueError:
            raise HTTPException(status_code=400, detail="invalid deadline format")
    if payload.title is not None:
        task.title = payload.title
    if payload.description is not None:
        task.description = payload.description
    if payload.project is not None:
        task.project = payload.project

    await session.commit()
    await session.refresh(task)
    return {"ok": True, "task": task.model_dump()}


@router.delete("/tasks/{task_id}")
async def delete_task(
    task_id: int,
    session: AsyncSession = Depends(get_session),
) -> dict:
    task = await session.get(Task, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="task not found")
    await session.delete(task)
    await session.commit()
    return {"ok": True, "deleted_id": task_id}


@router.get("/memory")
async def list_memory(
    conversation_id: str | None = Query(None),
    limit: int = Query(20, ge=1, le=100),
    session: AsyncSession = Depends(get_session),
) -> dict:
    stmt = select(Memory).order_by(Memory.id.desc()).limit(limit)
    if conversation_id:
        stmt = stmt.where(Memory.conversation_id == conversation_id)
    result = await session.execute(stmt)
    return {
        "entries": [
            {
                "id": m.id,
                "conversation_id": m.conversation_id,
                "summary": m.summary,
                "tools_used": m.tools_used,
                "created_at": m.created_at.isoformat() if m.created_at else None,
            }
            for m in result.scalars().all()
        ]
    }


@router.get("/health")
async def health() -> dict:
    return {"ok": True}


@router.post("/admin/run-digest")
async def admin_run_digest(request: Request) -> dict:
    """Trigger digest cron manually (test). Bỏ qua cooldown 22h."""
    from app.scheduler import cooldown
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from app.config import settings as _s

    key = f"digest:{datetime.now(ZoneInfo(_s.app_tz)).date().isoformat()}"
    cooldown.clear(key)
    await morning_digest_job(request.app.state.tg_app)
    return {"ok": True, "trigger": "morning_digest"}


@router.post("/admin/run-reminders")
async def admin_run_reminders(request: Request) -> dict:
    """Trigger reminder poll ngay lập tức."""
    await reminder_poll_job(request.app.state.tg_app)
    return {"ok": True, "trigger": "reminder_poll"}
