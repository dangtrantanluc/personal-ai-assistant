from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator

import structlog
from fastapi import FastAPI

from app.api import chat, google, tasks, webhook
from app.config import settings
from app.scheduler.runner import build_scheduler
from app.telegram_bot.handlers import build_telegram_app
from app.telegram_bot.runtime import set_tg_app

logging.basicConfig(level=getattr(logging, settings.log_level.upper(), logging.INFO))
structlog.configure(
    processors=[
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.add_log_level,
        structlog.processors.JSONRenderer(),
    ]
)
log = structlog.get_logger()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    tg_app = build_telegram_app()
    app.state.tg_app = tg_app
    set_tg_app(tg_app)

    await tg_app.initialize()
    await tg_app.start()

    if settings.telegram_mode == "polling":
        log.info("telegram_polling_started")
        await tg_app.updater.start_polling(drop_pending_updates=True)
    elif settings.telegram_mode == "webhook":
        if not settings.telegram_webhook_url:
            log.error("webhook_mode_but_no_url")
        else:
            await tg_app.bot.set_webhook(
                url=settings.telegram_webhook_url,
                secret_token=settings.telegram_webhook_secret or None,
                drop_pending_updates=True,
            )
            log.info("telegram_webhook_set", url=settings.telegram_webhook_url)
    else:
        log.warning("telegram_disabled", mode=settings.telegram_mode)

    scheduler = build_scheduler(tg_app)
    scheduler.start()
    app.state.scheduler = scheduler
    log.info("scheduler_started")

    try:
        yield
    finally:
        log.info("shutting_down")
        scheduler.shutdown(wait=False)
        if settings.telegram_mode == "polling" and tg_app.updater and tg_app.updater.running:
            await tg_app.updater.stop()
        await tg_app.stop()
        await tg_app.shutdown()


app = FastAPI(title="Personal AI Assistant", version="0.1.0", lifespan=lifespan)
app.include_router(chat.router)
app.include_router(tasks.router)
app.include_router(webhook.router)
app.include_router(google.router)


@app.get("/")
async def root() -> dict:
    return {"name": "personal-ai-assistant", "version": "0.1.0", "phase": "1"}
