from fastapi import APIRouter, Header, HTTPException, Request
from telegram import Update

from app.config import settings

router = APIRouter(tags=["telegram"])


@router.post("/webhook/telegram")
async def telegram_webhook(
    request: Request,
    x_telegram_bot_api_secret_token: str | None = Header(default=None),
) -> dict:
    """Webhook nhận update từ Telegram. Chỉ dùng khi TELEGRAM_MODE=webhook."""

    if settings.telegram_webhook_secret:
        if x_telegram_bot_api_secret_token != settings.telegram_webhook_secret:
            raise HTTPException(status_code=403, detail="bad secret token")

    tg_app = request.app.state.tg_app
    if tg_app is None:
        raise HTTPException(status_code=503, detail="telegram app not initialized")

    payload = await request.json()
    update = Update.de_json(payload, tg_app.bot)
    await tg_app.process_update(update)
    return {"ok": True}
