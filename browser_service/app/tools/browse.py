"""Generic browse() tool — LLM "nhìn" trang + tự click/type.

Dùng browser-use library: agent ReAct con nằm bên trong tool, có LLM riêng
(mặc định Gemini Flash qua OpenRouter — rẻ nhất cho browser task).

Cost ước tính (10 step):
  - Gemini Flash, no vision: ~$0.005-0.02
  - Haiku 4.5, no vision:    ~$0.02-0.05
  - Sonnet 4.6, with vision: ~$0.30-0.80

Hard cap mặc định: 15 step, 5 phút wall-clock.

Phase 4.5 scope: ad-hoc tasks (đọc trang động, điền form ngắn, scrape giá).
KHÔNG dùng cho gmail/calendar/banking (defer Phase 5 qua official API).
"""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import Any

import structlog

from app.config import settings

log = structlog.get_logger()


async def browse(
    task: str,
    max_steps: int | None = None,
    site: str | None = None,
    use_vision: bool | None = None,
) -> dict[str, Any]:
    """Khởi tạo browser-use Agent, chạy task, trả result + metadata."""

    if not settings.llm_api_key:
        return {
            "ok": False,
            "error": "browse() cần LLM_API_KEY / 9ROUTER_API_KEY (chưa set env)",
        }

    try:
        from browser_use import Agent, BrowserSession
        from browser_use.llm import ChatOpenAI
    except ImportError as e:
        return {
            "ok": False,
            "error": f"browser-use không cài: {e}",
        }

    steps = max_steps if max_steps is not None else settings.browse_max_steps
    steps = max(1, min(30, int(steps)))
    vision = use_vision if use_vision is not None else settings.browse_use_vision

    storage_state_path: str | None = None
    if site:
        p = Path(settings.storage_dir) / f"{site}.json"
        if p.exists():
            storage_state_path = str(p)

    llm = ChatOpenAI(
        model=settings.browse_llm_model,
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key,
    )

    session = BrowserSession(
        headless=settings.headless,
        storage_state=storage_state_path,
    )

    started = time.perf_counter()
    log.info("browse_start", task=task[:120], steps_cap=steps, vision=vision, site=site)

    try:
        agent = Agent(
            task=task,
            llm=llm,
            browser_session=session,
            use_vision=vision,
        )

        try:
            history = await asyncio.wait_for(
                agent.run(max_steps=steps),
                timeout=settings.browse_timeout_sec,
            )
        except asyncio.TimeoutError:
            return {
                "ok": False,
                "error": f"browse timeout sau {settings.browse_timeout_sec}s",
                "duration_sec": int(time.perf_counter() - started),
            }

        # browser-use trả kiểu khác nhau qua phiên bản — defensive
        final: str | None = None
        steps_taken = 0
        errors: list[str] = []

        if hasattr(history, "final_result"):
            try:
                final = history.final_result()
            except Exception:
                pass
        if final is None:
            final = str(history)

        if hasattr(history, "history") and history.history is not None:
            try:
                steps_taken = len(history.history)
            except Exception:
                pass

        if hasattr(history, "errors"):
            try:
                err_list = history.errors()
                if err_list:
                    errors = [str(e) for e in err_list if e]
            except Exception:
                pass

        duration = int(time.perf_counter() - started)
        log.info(
            "browse_done",
            steps_taken=steps_taken,
            duration_sec=duration,
            has_errors=bool(errors),
        )

        return {
            "ok": True,
            "result": (final or "").strip()[: settings.max_text_chars],
            "steps_taken": steps_taken,
            "max_steps": steps,
            "duration_sec": duration,
            "errors": errors[:5] if errors else [],
            "vision_used": vision,
        }

    except Exception as e:
        log.exception("browse_failed", error=str(e))
        return {
            "ok": False,
            "error": f"{type(e).__name__}: {e}",
            "duration_sec": int(time.perf_counter() - started),
        }
    finally:
        try:
            await session.close()
        except Exception:
            pass
