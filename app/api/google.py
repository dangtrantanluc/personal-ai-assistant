"""OAuth flow endpoints + status.

Flow user thực hiện 1 lần:
  1. Mở browser: http://localhost:8000/api/google/auth
  2. Đăng nhập Google + chấp thuận scopes
  3. Google redirect về /api/google/callback?code=... → backend lưu tokens
  4. Sau đó tools Gmail/Calendar dùng được
"""

from __future__ import annotations

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db.models import GoogleCreds
from app.db.session import get_session
from app.services.google_oauth import (
    build_flow,
    disconnect,
    fetch_user_email,
    upsert_credentials,
)

log = structlog.get_logger()

router = APIRouter(prefix="/api/google", tags=["google"])


@router.get("/auth")
async def auth_start() -> RedirectResponse:
    """Bắt đầu OAuth — redirect tới Google consent screen."""

    flow = build_flow()
    auth_url, _state = flow.authorization_url(
        access_type="offline",
        prompt="consent",
        include_granted_scopes="true",
    )
    return RedirectResponse(url=auth_url, status_code=302)


@router.get("/callback", response_class=HTMLResponse)
async def auth_callback(
    code: str | None = Query(None),
    error: str | None = Query(None),
    session: AsyncSession = Depends(get_session),
) -> HTMLResponse:
    """Nhận `code` từ Google → trao đổi tokens → lưu DB."""

    if error:
        return HTMLResponse(
            f"<h1>OAuth lỗi</h1><p>{error}</p>",
            status_code=400,
        )
    if not code:
        return HTMLResponse(
            "<h1>OAuth lỗi</h1><p>Thiếu ?code= từ Google</p>",
            status_code=400,
        )

    try:
        flow = build_flow()
        flow.fetch_token(code=code)
        creds = flow.credentials
    except Exception as e:
        log.exception("google_token_exchange_failed")
        return HTMLResponse(
            f"<h1>Lỗi exchange token</h1><pre>{type(e).__name__}: {e}</pre>",
            status_code=500,
        )

    email = await fetch_user_email(creds.token)
    await upsert_credentials(session, creds, email)

    return HTMLResponse(
        f"""<!doctype html>
<html><head><meta charset="utf-8"><title>Google connected</title>
<style>body{{font-family:system-ui;background:#0b0d10;color:#e6e9ef;padding:40px;max-width:600px;margin:auto}}
code{{background:#15181d;padding:2px 6px;border-radius:4px}}</style></head>
<body>
<h1>Đã kết nối Google</h1>
<p>Tài khoản: <code>{email or "(không lấy được email)"}</code></p>
<p>Scopes: <code>gmail.readonly, gmail.send, calendar.events</code></p>
<p>Bạn có thể đóng tab này. Tools Gmail / Calendar đã sẵn sàng.</p>
<p>Verify: <a href="/api/google/status" style="color:#5a8dee">/api/google/status</a></p>
</body></html>"""
    )


@router.get("/status")
async def status(session: AsyncSession = Depends(get_session)) -> dict:
    stmt = select(GoogleCreds).where(GoogleCreds.id == 1)
    res = await session.execute(stmt)
    row = res.scalar_one_or_none()
    if row is None:
        return {"linked": False}
    return {
        "linked": True,
        "email": row.email,
        "scopes": row.scopes,
        "token_expiry": row.token_expiry.isoformat() if row.token_expiry else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


@router.delete("/disconnect")
async def disconnect_endpoint(session: AsyncSession = Depends(get_session)) -> dict:
    ok = await disconnect(session)
    if not ok:
        raise HTTPException(status_code=404, detail="not linked")
    return {"ok": True}
