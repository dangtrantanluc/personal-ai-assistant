"""Memory layer: store + recall + summarize.

Pattern lấy từ pm-bbsw/agent/memory/manager.py + bb-pm-tools memory recall:
- Hybrid recall: recent-trong-cùng-conversation + vector-similar.
- Auto-summarize sau mỗi turn, fire-and-forget không block reply.
- recall_memory tool cho LLM tự gọi khi cần keyword cụ thể.
"""

from __future__ import annotations

from typing import Any

import structlog
from openai import AsyncOpenAI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db.models import Memory
from app.services.embedding import get_embedder

log = structlog.get_logger()

_summarizer: AsyncOpenAI | None = None


def _llm() -> AsyncOpenAI:
    global _summarizer
    if _summarizer is None:
        _summarizer = AsyncOpenAI(
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key,
        )
    return _summarizer


async def summarize_turn(user_text: str, reply_text: str) -> str:
    """LLM tóm tắt 1 turn thành 2 câu để embed + lưu."""

    resp = await _llm().chat.completions.create(
        model=settings.llm_model,
        messages=[
            {
                "role": "system",
                "content": (
                    "Tóm tắt cuộc trao đổi sau thành tối đa 2 câu tiếng Việt (<= 50 từ). "
                    "Ghi rõ chủ đề + kết quả (tạo task gì, kết luận gì). "
                    "Không thêm metadata, không bullet, không lời mào đầu."
                ),
            },
            {
                "role": "user",
                "content": f"User: {user_text}\n\nAssistant: {reply_text}",
            },
        ],
        temperature=0.2,
        max_tokens=160,
    )
    return (resp.choices[0].message.content or "").strip()


async def store_memory(
    session: AsyncSession,
    *,
    conversation_id: str | None,
    user_text: str,
    reply_text: str,
    summary: str,
    tools_used: list[str] | None = None,
    project_tags: list[str] | None = None,
    correlation_id: str | None = None,
) -> Memory:
    embedder = get_embedder()
    vec = await embedder.embed(summary or user_text)
    mem = Memory(
        conversation_id=conversation_id,
        user_text=user_text,
        reply_text=reply_text,
        summary=summary,
        embedding=vec,
        tools_used={"names": tools_used or []} if tools_used else None,
        project_tags=project_tags,
        correlation_id=correlation_id,
    )
    session.add(mem)
    await session.commit()
    await session.refresh(mem)
    return mem


async def search_memory(
    session: AsyncSession,
    *,
    query: str,
    conversation_id: str | None = None,
    limit: int | None = None,
) -> list[Memory]:
    """Hybrid: recent trong cùng conv + vector similar across all conv.

    Dedupe theo id, trả tối đa `limit + recent`."""

    limit = limit or settings.memory_recall_limit
    recent_limit = settings.memory_recent_limit

    results: list[Memory] = []
    seen: set[int] = set()

    if conversation_id and recent_limit > 0:
        stmt = (
            select(Memory)
            .where(Memory.conversation_id == conversation_id)
            .order_by(Memory.created_at.desc())
            .limit(recent_limit)
        )
        res = await session.execute(stmt)
        for m in res.scalars().all():
            if m.id not in seen:
                results.append(m)
                seen.add(m.id)

    try:
        embedder = get_embedder()
        query_vec = await embedder.embed(query)
        stmt = (
            select(Memory)
            .order_by(Memory.embedding.cosine_distance(query_vec))
            .limit(limit)
        )
        res = await session.execute(stmt)
        for m in res.scalars().all():
            if m.id not in seen:
                results.append(m)
                seen.add(m.id)
    except Exception as e:
        log.warning("memory_search_vector_failed", error=str(e))

    return results


async def build_memory_context(
    session: AsyncSession,
    *,
    user_text: str,
    conversation_id: str | None,
) -> str:
    """Tạo block 'BỐI CẢNH TRƯỚC ĐÓ' để append vào system prompt.

    Empty string nếu không có gì hoặc memory disabled."""

    if not settings.memory_enabled:
        return ""

    try:
        memories = await search_memory(
            session, query=user_text, conversation_id=conversation_id
        )
    except Exception as e:
        log.warning("memory_recall_failed", error=str(e))
        return ""

    if not memories:
        return ""

    lines = ["", "BỐI CẢNH TRƯỚC ĐÓ (tham khảo, không bắt buộc dùng):"]
    for i, m in enumerate(memories, 1):
        lines.append(f"  {i}. {m.summary}")
    return "\n".join(lines)


def extract_tools_used(messages: list[dict[str, Any]]) -> list[str]:
    """Lọc tool name từ assistant messages có tool_calls."""

    names: list[str] = []
    for msg in messages:
        if msg.get("role") != "assistant":
            continue
        for tc in msg.get("tool_calls") or []:
            name = tc.get("function", {}).get("name")
            if name and name not in names:
                names.append(name)
    return names
