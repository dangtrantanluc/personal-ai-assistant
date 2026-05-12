from __future__ import annotations

import asyncio

import structlog
from telegram import Update
from telegram.constants import ChatAction
from telegram.ext import (
    Application,
    ApplicationBuilder,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from app.agent.loop import run_agent
from app.config import settings
from app.db.session import SessionLocal
from app.services.digest import build_digest_text, build_overdue_text, build_today_text
from app.services.input_relay import InputRelay

log = structlog.get_logger()


def _user_allowed(update: Update) -> bool:
    allowed = settings.allowed_user_ids
    if not allowed:
        return True
    return bool(update.effective_user and update.effective_user.id in allowed)


async def _cmd_start(update: Update, _: ContextTypes.DEFAULT_TYPE) -> None:
    if not _user_allowed(update):
        await update.message.reply_text("Bot này chỉ dành cho 1 user. Bạn không có quyền dùng.")
        return
    await update.message.reply_text(
        "Chào! Tôi là trợ lý cá nhân của bạn.\n\n"
        "Bạn có thể nói tự nhiên, ví dụ:\n"
        "  - Tạo task review schema deadline thứ 5\n"
        "  - Tôi có task gì hôm nay?\n"
        "  - Task số 3 xong rồi\n"
        "  - Ghi chú vào task 2: đã hỏi tanluc"
    )


async def _cmd_help(update: Update, _: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "Lệnh:\n"
        "/start    - giới thiệu\n"
        "/help     - lệnh này\n"
        "/digest   - tổng hợp đầy đủ (quá hạn + hôm nay + sắp tới)\n"
        "/today    - task có deadline hôm nay\n"
        "/overdue  - task quá hạn\n"
        "/cancel   - huỷ câu hỏi bot đang chờ trả lời\n\n"
        "Còn lại bạn cứ nói tự nhiên, tôi tự hiểu."
    )


async def _cmd_cancel(update: Update, _: ContextTypes.DEFAULT_TYPE) -> None:
    if not _user_allowed(update):
        return
    cancelled = await InputRelay.cancel(update.effective_chat.id)
    if cancelled:
        await update.message.reply_text("Đã huỷ câu hỏi đang chờ.")
    else:
        await update.message.reply_text("Không có câu hỏi nào đang chờ.")


async def _run_fast_path(update: Update, builder) -> None:
    if not _user_allowed(update):
        return
    try:
        async with SessionLocal() as session:
            text = await builder(session)
    except Exception as e:
        log.exception("fast_path_error", error=str(e))
        text = f"Lỗi: {type(e).__name__}"
    await update.message.reply_text(text)


async def _cmd_digest(update: Update, _: ContextTypes.DEFAULT_TYPE) -> None:
    await _run_fast_path(update, build_digest_text)


async def _cmd_today(update: Update, _: ContextTypes.DEFAULT_TYPE) -> None:
    await _run_fast_path(update, build_today_text)


async def _cmd_overdue(update: Update, _: ContextTypes.DEFAULT_TYPE) -> None:
    await _run_fast_path(update, build_overdue_text)


async def _send_ack_after(context: ContextTypes.DEFAULT_TYPE, chat_id: int, delay: int) -> None:
    """Background task — gửi ack nếu agent xử lý lâu hơn `delay`s."""
    try:
        await asyncio.sleep(delay)
        await context.bot.send_message(
            chat_id=chat_id,
            text="Đang xử lý, hơi lâu một chút (có thể đang gọi browser/tool nặng)...",
        )
    except asyncio.CancelledError:
        pass
    except Exception as e:
        log.warning("ack_failed", error=str(e))


async def _on_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _user_allowed(update):
        return
    if not update.message or not update.message.text:
        return

    text = update.message.text
    chat_id = update.effective_chat.id

    # Nếu agent đang chờ input (ask_user tool đang block), divert tin nhắn này
    # vào InputRelay thay vì chạy 1 agent loop mới.
    if await InputRelay.submit(chat_id, text):
        return

    msg_id = update.message.message_id
    correlation_id = f"tg:{chat_id}:{msg_id}"

    await context.bot.send_chat_action(chat_id=chat_id, action=ChatAction.TYPING)

    ack_task = asyncio.create_task(
        _send_ack_after(context, chat_id, settings.ack_delay_sec)
    )

    try:
        async with SessionLocal() as session:
            reply = await run_agent(
                user_text=text,
                session=session,
                correlation_id=correlation_id,
                source="telegram",
            )
    except Exception as e:
        log.exception("agent_error", text=text, error=str(e))
        reply = f"Có lỗi khi xử lý: {type(e).__name__}. Bạn thử lại nhé."
    finally:
        ack_task.cancel()

    await update.message.reply_text(reply)


def build_telegram_app() -> Application:
    app = ApplicationBuilder().token(settings.telegram_bot_token).build()
    app.add_handler(CommandHandler("start", _cmd_start))
    app.add_handler(CommandHandler("help", _cmd_help))
    app.add_handler(CommandHandler("digest", _cmd_digest))
    app.add_handler(CommandHandler("today", _cmd_today))
    app.add_handler(CommandHandler("overdue", _cmd_overdue))
    app.add_handler(CommandHandler("cancel", _cmd_cancel))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, _on_message))
    return app
