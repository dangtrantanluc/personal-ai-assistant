"""Google OAuth 2.0 flow + credential storage.

Flow:
  1. User GET /api/google/auth → 302 → Google consent screen
  2. Google redirect → /api/google/callback?code=XXX
  3. Backend exchange code → tokens, lưu DB
  4. Tools dùng `get_credentials()` (auto refresh nếu expired)
"""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Optional

import httpx
import structlog
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db.models import GoogleCreds

log = structlog.get_logger()

SCOPES = [
    "openid",
    "https://www.googleapis.com/auth/userinfo.email",
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/calendar.events",
]

_TOKEN_URI = "https://oauth2.googleapis.com/token"


def _client_config() -> dict:
    return {
        "web": {
            "client_id": settings.google_client_id,
            "client_secret": settings.google_client_secret,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": _TOKEN_URI,
            "redirect_uris": [settings.google_redirect_uri],
        }
    }


def build_flow() -> Flow:
    if not (settings.google_client_id and settings.google_client_secret):
        raise RuntimeError("Chưa set GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET trong .env")
    return Flow.from_client_config(
        _client_config(),
        scopes=SCOPES,
        redirect_uri=settings.google_redirect_uri,
    )


async def fetch_user_email(access_token: str) -> str | None:
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(
                "https://www.googleapis.com/oauth2/v1/userinfo",
                headers={"Authorization": f"Bearer {access_token}"},
            )
            if resp.is_success:
                return resp.json().get("email")
    except Exception as e:
        log.warning("fetch_user_email_failed", error=str(e))
    return None


async def upsert_credentials(session: AsyncSession, creds: Credentials, email: str | None) -> None:
    stmt = select(GoogleCreds).where(GoogleCreds.id == 1)
    res = await session.execute(stmt)
    row = res.scalar_one_or_none()

    if row is None:
        row = GoogleCreds(
            id=1,
            refresh_token=creds.refresh_token or "",
            access_token=creds.token,
            token_expiry=creds.expiry,
            email=email,
            scopes=list(creds.scopes) if creds.scopes else None,
        )
        session.add(row)
    else:
        # Google chỉ trả refresh_token lần đầu — giữ cái cũ nếu lần này không có
        if creds.refresh_token:
            row.refresh_token = creds.refresh_token
        row.access_token = creds.token
        row.token_expiry = creds.expiry
        if email:
            row.email = email
        if creds.scopes:
            row.scopes = list(creds.scopes)
    await session.commit()


async def get_credentials(session: AsyncSession) -> Optional[Credentials]:
    """Load creds từ DB, auto refresh nếu expired. None nếu chưa link."""

    stmt = select(GoogleCreds).where(GoogleCreds.id == 1)
    res = await session.execute(stmt)
    row = res.scalar_one_or_none()
    if row is None or not row.refresh_token:
        return None

    creds = Credentials(
        token=row.access_token,
        refresh_token=row.refresh_token,
        token_uri=_TOKEN_URI,
        client_id=settings.google_client_id,
        client_secret=settings.google_client_secret,
        scopes=row.scopes,
    )

    if not creds.valid:
        try:
            await asyncio.to_thread(creds.refresh, GoogleRequest())
            row.access_token = creds.token
            row.token_expiry = creds.expiry
            await session.commit()
            log.info("google_creds_refreshed")
        except Exception as e:
            log.warning("google_creds_refresh_failed", error=str(e))
            return None

    return creds


async def disconnect(session: AsyncSession) -> bool:
    stmt = select(GoogleCreds).where(GoogleCreds.id == 1)
    res = await session.execute(stmt)
    row = res.scalar_one_or_none()
    if row is None:
        return False
    await session.delete(row)
    await session.commit()
    return True
