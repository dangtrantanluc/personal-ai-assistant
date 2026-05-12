from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import case, nulls_last, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db.models import Note, Reminder, Task
from app.services.browser_client import call_browser
from app.services.google_api import (
    calendar_create_event as google_calendar_create_event,
    calendar_list_upcoming as google_calendar_list_upcoming,
    gmail_list_unread as google_gmail_list_unread,
    gmail_send as google_gmail_send,
)
from app.services.google_oauth import get_credentials
from app.services.input_relay import InputRelay
from app.services.memory import search_memory
from app.telegram_bot.runtime import get_tg_app

TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "create_task",
            "description": "Tạo 1 task mới. Dùng khi user yêu cầu tạo việc cần làm.",
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "Tiêu đề task, ngắn gọn."},
                    "description": {"type": "string", "description": "Mô tả chi tiết (optional)."},
                    "deadline": {
                        "type": "string",
                        "description": "Deadline ISO 8601, vd '2026-05-15T23:59:00+07:00'. Bỏ trống nếu không có.",
                    },
                    "priority": {
                        "type": "string",
                        "enum": ["low", "med", "high"],
                        "description": "Mặc định 'med'.",
                    },
                    "project": {
                        "type": "string",
                        "description": "Tag dự án (vd 'glowup', 'personal'). Optional.",
                    },
                },
                "required": ["title"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_tasks",
            "description": "Liệt kê task. Dùng khi user hỏi 'task nào', 'việc gì hôm nay'.",
            "parameters": {
                "type": "object",
                "properties": {
                    "status": {
                        "type": "string",
                        "enum": ["todo", "doing", "done", "all"],
                        "description": "Mặc định 'todo'. Dùng 'all' để xem hết.",
                    },
                    "project": {"type": "string", "description": "Lọc theo project tag."},
                    "limit": {"type": "integer", "description": "Mặc định 20, max 50."},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "complete_task",
            "description": "Đánh dấu task xong. Dùng khi user nói 'X xong rồi'.",
            "parameters": {
                "type": "object",
                "properties": {
                    "task_id": {"type": "integer", "description": "ID task cần đánh dấu xong."},
                },
                "required": ["task_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_deadline",
            "description": "Đổi deadline 1 task.",
            "parameters": {
                "type": "object",
                "properties": {
                    "task_id": {"type": "integer"},
                    "deadline": {
                        "type": "string",
                        "description": "ISO 8601, vd '2026-05-15T23:59:00+07:00'.",
                    },
                },
                "required": ["task_id", "deadline"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_reminder",
            "description": (
                "Đặt nhắc nhở cho 1 task. Bot sẽ DM Telegram đúng thời điểm. "
                "Dùng khi user nói 'nhắc tôi lúc X', 'ping tôi trước Y phút'."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "task_id": {"type": "integer"},
                    "fire_at": {
                        "type": "string",
                        "description": "Thời điểm fire ISO 8601 (vd '2026-05-15T14:00:00+07:00').",
                    },
                    "message": {
                        "type": "string",
                        "description": "Lời nhắc tuỳ chọn. Bỏ trống thì bot dùng default.",
                    },
                },
                "required": ["task_id", "fire_at"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "recall_memory",
            "description": (
                "Tra lại các đoạn hội thoại / quyết định cũ. "
                "Dùng khi user hỏi 'lần trước tôi quyết gì về X', 'tôi đã nói gì hôm Y'."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Từ khoá hoặc câu mô tả cần tra (vd 'schema Glowup', 'kế hoạch quý 2').",
                    },
                    "limit": {"type": "integer", "description": "Mặc định 5, max 10."},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_article",
            "description": (
                "Mở 1 URL và trả về tiêu đề + nội dung article đã extract sạch. "
                "Dùng khi user gửi link kèm 'tóm tắt giúp', 'đọc bài này', 'có gì hay trong url X'."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {
                        "type": "string",
                        "description": "URL absolute http(s)://...",
                    },
                },
                "required": ["url"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "browse",
            "description": (
                "Mở browser và tự thực hiện 1 task động nhiều bước. Đây là tool đắt + chậm "
                "(~$0.01-0.10 mỗi task, 30s-3 phút). DÙNG KHI: cần click/scroll/điền form "
                "trên trang động (SPA). KHÔNG dùng khi read_article hoặc fetch_text đã đủ. "
                "KHÔNG dùng cho Gmail/Calendar/banking (defer Phase 5 qua API riêng)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "task": {
                        "type": "string",
                        "description": "Mô tả rõ ràng task, vd 'tìm giá iPhone 16 Pro 256GB trên tiki.vn'.",
                    },
                    "max_steps": {
                        "type": "integer",
                        "description": "Cap số step (default 15, max 30).",
                    },
                },
                "required": ["task"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "fetch_text",
            "description": (
                "Mở 1 URL và lấy text. Có CSS selector → chỉ element đầu tiên match. "
                "Dùng khi cần thông tin cụ thể: giá sản phẩm, header, thông số."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {"type": "string"},
                    "selector": {
                        "type": "string",
                        "description": "CSS selector (vd '.price', 'h1', '[data-testid=price]'). Bỏ trống = full body.",
                    },
                },
                "required": ["url"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "gmail_list_unread",
            "description": (
                "Liệt kê email chưa đọc trong inbox Gmail (qua official API, không scrape). "
                "Trả từ + subject + snippet, KHÔNG đọc full body (đỡ token + privacy)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "max_results": {"type": "integer", "description": "Mặc định 10, max 50."},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "gmail_send",
            "description": (
                "Gửi email plain-text qua Gmail. CHỈ DÙNG khi user yêu cầu rõ "
                "('gửi email cho X', 'reply X'). KHÔNG bao giờ tự ý gửi."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "to": {"type": "string", "description": "Email người nhận"},
                    "subject": {"type": "string"},
                    "body": {"type": "string", "description": "Nội dung plain text"},
                },
                "required": ["to", "subject", "body"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "calendar_list_upcoming",
            "description": "Liệt kê event sắp tới N ngày trong Google Calendar.",
            "parameters": {
                "type": "object",
                "properties": {
                    "days": {"type": "integer", "description": "Window N ngày. Default 7."},
                    "max_results": {"type": "integer", "description": "Default 20."},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "calendar_create_event",
            "description": (
                "Tạo event mới trong Google Calendar (calendar primary). "
                "Thời gian ISO 8601, timezone mặc định Asia/Ho_Chi_Minh."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "start": {
                        "type": "string",
                        "description": "ISO 8601, vd '2026-05-15T14:00:00+07:00'.",
                    },
                    "end": {
                        "type": "string",
                        "description": "ISO 8601. Bỏ trống = start + 1h.",
                    },
                    "description": {"type": "string"},
                    "location": {"type": "string"},
                },
                "required": ["title", "start"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "ask_user",
            "description": (
                "Hỏi user 1 câu qua Telegram và chờ trả lời. Dùng cho: lấy OTP từ user, "
                "xác nhận trước hành động không thể undo, chọn 1 trong nhiều option khi ambiguous. "
                "BLOCK loop cho đến khi user reply (hoặc timeout). KHÔNG dùng để hỏi vu vơ."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "prompt": {
                        "type": "string",
                        "description": "Câu hỏi tiếng Việt rõ ràng, vd 'Nhập OTP gửi tới Gmail bạn:'.",
                    },
                    "timeout_sec": {
                        "type": "integer",
                        "description": "Tối đa bao nhiêu giây chờ. Default 180, max 600.",
                    },
                },
                "required": ["prompt"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "add_note",
            "description": "Thêm note vào 1 task. Dùng khi user nói 'ghi chú vào task X: ...'.",
            "parameters": {
                "type": "object",
                "properties": {
                    "task_id": {"type": "integer"},
                    "content": {"type": "string"},
                },
                "required": ["task_id", "content"],
            },
        },
    },
]


def _parse_deadline(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _task_dict(t: Task) -> dict[str, Any]:
    return {
        "id": t.id,
        "title": t.title,
        "status": t.status,
        "priority": t.priority,
        "deadline": t.deadline.isoformat() if t.deadline else None,
        "project": t.project,
    }


async def create_task(
    session: AsyncSession,
    title: str,
    description: str | None = None,
    deadline: str | None = None,
    priority: str = "med",
    project: str | None = None,
) -> dict[str, Any]:
    task = Task(
        title=title,
        description=description,
        deadline=_parse_deadline(deadline),
        priority=priority if priority in {"low", "med", "high"} else "med",
        project=project,
        status="todo",
    )
    session.add(task)
    await session.commit()
    await session.refresh(task)
    return {"ok": True, "task": _task_dict(task)}


async def list_tasks(
    session: AsyncSession,
    status: str = "todo",
    project: str | None = None,
    limit: int = 20,
) -> dict[str, Any]:
    limit = max(1, min(50, int(limit)))
    priority_rank = case(
        {"high": 0, "med": 1, "low": 2},
        value=Task.priority,
        else_=3,
    )
    stmt = select(Task)
    if status != "all":
        stmt = stmt.where(Task.status == status)
    if project:
        stmt = stmt.where(Task.project == project)
    stmt = stmt.order_by(priority_rank, nulls_last(Task.deadline.asc())).limit(limit)
    result = await session.execute(stmt)
    tasks = result.scalars().all()
    return {"ok": True, "count": len(tasks), "tasks": [_task_dict(t) for t in tasks]}


async def complete_task(session: AsyncSession, task_id: int) -> dict[str, Any]:
    task = await session.get(Task, task_id)
    if not task:
        return {"ok": False, "error": f"Không tìm thấy task #{task_id}"}
    task.status = "done"
    task.completed_at = datetime.now(tz=timezone.utc)
    await session.commit()
    await session.refresh(task)
    return {"ok": True, "task": _task_dict(task)}


async def set_deadline(session: AsyncSession, task_id: int, deadline: str) -> dict[str, Any]:
    task = await session.get(Task, task_id)
    if not task:
        return {"ok": False, "error": f"Không tìm thấy task #{task_id}"}
    task.deadline = _parse_deadline(deadline)
    await session.commit()
    await session.refresh(task)
    return {"ok": True, "task": _task_dict(task)}


async def set_reminder(
    session: AsyncSession,
    task_id: int,
    fire_at: str,
    message: str | None = None,
) -> dict[str, Any]:
    task = await session.get(Task, task_id)
    if not task:
        return {"ok": False, "error": f"Không tìm thấy task #{task_id}"}
    fire_dt = _parse_deadline(fire_at)
    if fire_dt is None:
        return {"ok": False, "error": "fire_at không hợp lệ"}
    reminder = Reminder(task_id=task_id, fire_at=fire_dt, message=message)
    session.add(reminder)
    await session.commit()
    await session.refresh(reminder)
    return {
        "ok": True,
        "reminder_id": reminder.id,
        "task_id": task_id,
        "fire_at": fire_dt.isoformat(),
    }


async def recall_memory(
    session: AsyncSession,
    query: str,
    limit: int = 5,
) -> dict[str, Any]:
    limit = max(1, min(10, int(limit)))
    memories = await search_memory(session, query=query, limit=limit)
    return {
        "ok": True,
        "count": len(memories),
        "memories": [
            {
                "id": m.id,
                "summary": m.summary,
                "conversation_id": m.conversation_id,
                "created_at": m.created_at.isoformat() if m.created_at else None,
            }
            for m in memories
        ],
    }


async def read_article(session: AsyncSession, url: str) -> dict[str, Any]:
    """Forward sang browser_service. Session không dùng nhưng giữ signature đồng nhất."""
    result = await call_browser("/read-article", {"url": url})
    if result.get("ok") and result.get("text"):
        # Trim text payload trước khi trả LLM (đỡ đốt token)
        result["text"] = result["text"][:6000]
    return result


async def fetch_text(
    session: AsyncSession,
    url: str,
    selector: str | None = None,
) -> dict[str, Any]:
    result = await call_browser(
        "/fetch-text",
        {"url": url, "selector": selector} if selector else {"url": url},
    )
    if result.get("ok") and result.get("text"):
        result["text"] = result["text"][:4000]
    return result


async def browse(
    session: AsyncSession,
    task: str,
    max_steps: int | None = None,
) -> dict[str, Any]:
    """Forward sang browser_service /browse. Trim text payload trước khi trả LLM."""
    payload: dict[str, Any] = {"task": task}
    if max_steps is not None:
        payload["max_steps"] = max_steps
    result = await call_browser("/browse", payload)
    if result.get("ok") and result.get("result"):
        result["result"] = result["result"][:6000]
    return result


async def _ensure_google_creds(session: AsyncSession) -> dict[str, Any] | None:
    """Trả creds hoặc dict error nếu chưa link."""
    creds = await get_credentials(session)
    if creds is None:
        return None
    return creds  # type: ignore[return-value]


async def gmail_list_unread(
    session: AsyncSession,
    max_results: int = 10,
) -> dict[str, Any]:
    creds = await get_credentials(session)
    if creds is None:
        return {"ok": False, "error": "Chưa link Google. Vào /api/google/auth để kết nối."}
    return await google_gmail_list_unread(creds, max_results=max_results)


async def gmail_send(
    session: AsyncSession,
    to: str,
    subject: str,
    body: str,
) -> dict[str, Any]:
    creds = await get_credentials(session)
    if creds is None:
        return {"ok": False, "error": "Chưa link Google. Vào /api/google/auth để kết nối."}
    return await google_gmail_send(creds, to=to, subject=subject, body=body)


async def calendar_list_upcoming(
    session: AsyncSession,
    days: int = 7,
    max_results: int = 20,
) -> dict[str, Any]:
    creds = await get_credentials(session)
    if creds is None:
        return {"ok": False, "error": "Chưa link Google. Vào /api/google/auth để kết nối."}
    return await google_calendar_list_upcoming(creds, days=days, max_results=max_results)


async def calendar_create_event(
    session: AsyncSession,
    title: str,
    start: str,
    end: str | None = None,
    description: str | None = None,
    location: str | None = None,
) -> dict[str, Any]:
    creds = await get_credentials(session)
    if creds is None:
        return {"ok": False, "error": "Chưa link Google. Vào /api/google/auth để kết nối."}
    return await google_calendar_create_event(
        creds, title=title, start=start, end=end,
        description=description, location=location,
    )


async def ask_user(
    session: AsyncSession,
    prompt: str,
    timeout_sec: int = 180,
) -> dict[str, Any]:
    """Ping owner qua Telegram, chờ reply. Trả {ok, answer} hoặc {ok=False, error}."""

    chat_id = settings.owner_chat_id
    if chat_id is None:
        return {"ok": False, "error": "Không có owner_chat_id để ping (set TELEGRAM_OWNER_CHAT_ID)"}

    tg_app = get_tg_app()
    if tg_app is None:
        return {"ok": False, "error": "Telegram chưa active (source=api?)"}

    timeout = max(10, min(600, int(timeout_sec)))
    try:
        await tg_app.bot.send_message(chat_id=chat_id, text=f"[CẦN INPUT] {prompt}")
    except Exception as e:
        return {"ok": False, "error": f"Không gửi được prompt: {e}"}

    answer = await InputRelay.ask(chat_id, timeout_sec=timeout)
    if answer is None:
        return {"ok": False, "error": f"User không trả lời trong {timeout}s hoặc đã cancel"}
    return {"ok": True, "answer": answer}


async def add_note(session: AsyncSession, task_id: int, content: str) -> dict[str, Any]:
    task = await session.get(Task, task_id)
    if not task:
        return {"ok": False, "error": f"Không tìm thấy task #{task_id}"}
    note = Note(task_id=task_id, content=content)
    session.add(note)
    await session.commit()
    await session.refresh(note)
    return {"ok": True, "note_id": note.id, "task_id": task_id}


TOOL_HANDLERS = {
    "create_task": create_task,
    "list_tasks": list_tasks,
    "complete_task": complete_task,
    "set_deadline": set_deadline,
    "set_reminder": set_reminder,
    "recall_memory": recall_memory,
    "read_article": read_article,
    "fetch_text": fetch_text,
    "browse": browse,
    "gmail_list_unread": gmail_list_unread,
    "gmail_send": gmail_send,
    "calendar_list_upcoming": calendar_list_upcoming,
    "calendar_create_event": calendar_create_event,
    "ask_user": ask_user,
    "add_note": add_note,
}
