from __future__ import annotations

import asyncio
import json
import time
from typing import Any, AsyncIterator

import structlog
from openai import AsyncOpenAI
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.prompt import build_system_prompt
from app.agent.tools import TOOL_HANDLERS, TOOL_SCHEMAS
from app.config import settings
from app.db.models import AuditLog
from app.db.session import SessionLocal
from app.services.memory import (
    build_memory_context,
    extract_tools_used,
    store_memory,
    summarize_turn,
)

log = structlog.get_logger()

_llm: AsyncOpenAI | None = None


def _client() -> AsyncOpenAI:
    global _llm
    if _llm is None:
        _llm = AsyncOpenAI(
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key,
        )
    return _llm


async def _record_audit(
    session: AsyncSession,
    tool: str,
    args: dict[str, Any],
    result: dict[str, Any] | None,
    error: str | None,
    duration_ms: int,
    correlation_id: str | None,
    source: str,
) -> None:
    try:
        entry = AuditLog(
            tool=tool,
            args_json=args,
            result_json=result,
            error_message=error,
            duration_ms=duration_ms,
            correlation_id=correlation_id,
            source=source,
        )
        session.add(entry)
        await session.commit()
    except Exception:
        log.exception("audit_log_failed", tool=tool)


async def _execute_tool_call(
    session: AsyncSession,
    name: str,
    raw_args: str,
    correlation_id: str | None,
    source: str,
) -> dict[str, Any]:
    started = time.perf_counter()
    try:
        args = json.loads(raw_args) if raw_args else {}
    except json.JSONDecodeError as e:
        result = {"ok": False, "error": f"Tool args invalid JSON: {e}"}
        await _record_audit(
            session, name, {"raw": raw_args}, result, str(e),
            int((time.perf_counter() - started) * 1000), correlation_id, source,
        )
        return result

    handler = TOOL_HANDLERS.get(name)
    if handler is None:
        result = {"ok": False, "error": f"Unknown tool: {name}"}
        await _record_audit(
            session, name, args, result, "unknown tool",
            int((time.perf_counter() - started) * 1000), correlation_id, source,
        )
        return result

    try:
        result = await handler(session=session, **args)
        await _record_audit(
            session, name, args, result, None,
            int((time.perf_counter() - started) * 1000), correlation_id, source,
        )
        return result
    except Exception as e:
        log.exception("tool_error", tool=name, args=args)
        result = {"ok": False, "error": f"{type(e).__name__}: {e}"}
        await _record_audit(
            session, name, args, result, str(e),
            int((time.perf_counter() - started) * 1000), correlation_id, source,
        )
        return result


async def _store_memory_async(
    user_text: str,
    reply_text: str,
    correlation_id: str | None,
    tools_used: list[str],
) -> None:
    """Fire-and-forget: tóm tắt + embed + lưu memory sau khi reply đã gửi."""

    try:
        summary = await summarize_turn(user_text, reply_text)
        if not summary:
            return
        async with SessionLocal() as session:
            await store_memory(
                session,
                conversation_id=correlation_id,
                user_text=user_text,
                reply_text=reply_text,
                summary=summary,
                tools_used=tools_used,
                correlation_id=correlation_id,
            )
        log.info("memory_stored", correlation_id=correlation_id)
    except Exception as e:
        log.warning("memory_store_failed", error=str(e))


async def run_agent_stream(
    user_text: str,
    session: AsyncSession,
    correlation_id: str | None = None,
    source: str = "chat",
) -> AsyncIterator[dict[str, Any]]:
    """Async generator yield event cho SSE.

    Event types:
      - {"type":"tool_call",   "data":{"name":...}}      khi LLM gọi tool
      - {"type":"tool_result", "data":{"name":..., "ok":bool}}  sau tool exec
      - {"type":"delta",       "data":{"text":...}}      chunk reply (Phase 5b: 1 chunk)
      - {"type":"done"}                                  end
      - {"type":"error",       "data":{"message":...}}   fatal
    """

    memory_block = await build_memory_context(
        session, user_text=user_text, conversation_id=correlation_id
    )

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": build_system_prompt() + memory_block},
        {"role": "user", "content": user_text},
    ]
    final_reply = ""

    for _step in range(settings.llm_max_steps):
        response = await _client().chat.completions.create(
            model=settings.llm_model,
            messages=messages,
            tools=TOOL_SCHEMAS,
            tool_choice="auto",
            temperature=settings.llm_temperature,
        )
        msg = response.choices[0].message

        if not msg.tool_calls:
            final_reply = (msg.content or "").strip() or "(Bot không trả lời gì.)"
            yield {"type": "delta", "data": {"text": final_reply}}
            if settings.memory_enabled:
                tools_used = extract_tools_used(messages)
                asyncio.create_task(
                    _store_memory_async(user_text, final_reply, correlation_id, tools_used)
                )
            yield {"type": "done"}
            return

        messages.append(
            {
                "role": "assistant",
                "content": msg.content,
                "tool_calls": [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.function.name,
                            "arguments": tc.function.arguments,
                        },
                    }
                    for tc in msg.tool_calls
                ],
            }
        )

        for tc in msg.tool_calls:
            yield {"type": "tool_call", "data": {"name": tc.function.name}}
            result = await _execute_tool_call(
                session=session,
                name=tc.function.name,
                raw_args=tc.function.arguments,
                correlation_id=correlation_id,
                source=source,
            )
            yield {
                "type": "tool_result",
                "data": {"name": tc.function.name, "ok": bool(result.get("ok"))},
            }
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": json.dumps(result, ensure_ascii=False, default=str),
                }
            )

    log.warning("max_steps_reached", step=settings.llm_max_steps)
    final_reply = "Đã đạt giới hạn số bước suy luận. Bạn thử diễn đạt lại ngắn gọn hơn nhé."
    yield {"type": "delta", "data": {"text": final_reply}}
    yield {"type": "done"}


async def run_agent(
    user_text: str,
    session: AsyncSession,
    correlation_id: str | None = None,
    source: str = "chat",
) -> str:
    """Wrapper non-stream — gom delta thành 1 string. Telegram dùng path này."""

    parts: list[str] = []
    async for event in run_agent_stream(
        user_text=user_text,
        session=session,
        correlation_id=correlation_id,
        source=source,
    ):
        if event["type"] == "delta":
            parts.append(event["data"]["text"])
        elif event["type"] == "error":
            return event["data"].get("message", "Lỗi không xác định")
    return "".join(parts) or "(Bot không trả lời gì.)"
