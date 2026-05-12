"""Singleton tham chiếu Application của python-telegram-bot.

Đặt sau khi `build_telegram_app()` chạy trong lifespan, đọc từ bất kỳ module
khác (vd tool ask_user) để bot.send_message ngoài context handler.
"""

from __future__ import annotations

from telegram.ext import Application

_tg_app: Application | None = None


def set_tg_app(app: Application) -> None:
    global _tg_app
    _tg_app = app


def get_tg_app() -> Application | None:
    return _tg_app
