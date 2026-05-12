"""Human-in-loop input relay.

Khi LLM cần input từ user (OTP, xác nhận, chọn lựa) → tạo `Future` chờ user
reply qua Telegram. Telegram handler check pending trước khi chạy agent — nếu
có pending cho `chat_id` đó, divert tin nhắn vào Future thay vì gọi LLM mới.

Personal: 1 user = 1 chat = ít nhất 1 pending tại một thời điểm.
Reset pending mỗi lần `ask` mới (cancel cái cũ).
"""

from __future__ import annotations

import asyncio
import structlog

log = structlog.get_logger()


class InputRelay:
    _pending: dict[int, asyncio.Future[str]] = {}
    _lock = asyncio.Lock()

    @classmethod
    async def ask(cls, chat_id: int, timeout_sec: int = 180) -> str | None:
        """Tạo Future, await user reply qua Telegram. None nếu timeout."""

        async with cls._lock:
            old = cls._pending.pop(chat_id, None)
            if old and not old.done():
                old.cancel()
            fut: asyncio.Future[str] = asyncio.get_event_loop().create_future()
            cls._pending[chat_id] = fut

        log.info("input_relay_awaiting", chat_id=chat_id, timeout=timeout_sec)
        try:
            return await asyncio.wait_for(fut, timeout=timeout_sec)
        except asyncio.TimeoutError:
            log.warning("input_relay_timeout", chat_id=chat_id)
            return None
        except asyncio.CancelledError:
            return None
        finally:
            async with cls._lock:
                cls._pending.pop(chat_id, None)

    @classmethod
    async def submit(cls, chat_id: int, text: str) -> bool:
        """Trả True nếu có pending future để resolve. False = không có ai chờ."""

        async with cls._lock:
            fut = cls._pending.pop(chat_id, None)
        if fut and not fut.done():
            fut.set_result(text)
            log.info("input_relay_submitted", chat_id=chat_id)
            return True
        return False

    @classmethod
    async def cancel(cls, chat_id: int) -> bool:
        """User chủ động hủy chờ (slash /cancel)."""

        async with cls._lock:
            fut = cls._pending.pop(chat_id, None)
        if fut and not fut.done():
            fut.cancel()
            return True
        return False

    @classmethod
    def has_pending(cls, chat_id: int) -> bool:
        fut = cls._pending.get(chat_id)
        return fut is not None and not fut.done()
