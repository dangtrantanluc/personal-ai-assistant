"""Gmail + Calendar API wrappers (async-wrapped sync google-api-python-client).

Tất cả call sync google client → `asyncio.to_thread` để không block event loop.
"""

from __future__ import annotations

import asyncio
import base64
from datetime import datetime, timedelta, timezone
from email.mime.text import MIMEText
from typing import Any
from zoneinfo import ZoneInfo

import structlog
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from app.config import settings

log = structlog.get_logger()


def _gmail(creds: Credentials):
    return build("gmail", "v1", credentials=creds, cache_discovery=False)


def _calendar(creds: Credentials):
    return build("calendar", "v3", credentials=creds, cache_discovery=False)


# ─── Gmail ──────────────────────────────────────────────────────

def _list_unread_sync(creds: Credentials, max_results: int) -> list[dict[str, Any]]:
    svc = _gmail(creds)
    resp = svc.users().messages().list(
        userId="me", q="is:unread in:inbox", maxResults=max_results
    ).execute()
    ids = [m["id"] for m in resp.get("messages", [])]

    out = []
    for mid in ids:
        m = svc.users().messages().get(
            userId="me", id=mid, format="metadata",
            metadataHeaders=["From", "Subject", "Date"],
        ).execute()
        headers = {h["name"]: h["value"] for h in m.get("payload", {}).get("headers", [])}
        out.append({
            "id": mid,
            "from": headers.get("From", ""),
            "subject": headers.get("Subject", "(no subject)"),
            "date": headers.get("Date", ""),
            "snippet": m.get("snippet", "")[:200],
        })
    return out


async def gmail_list_unread(creds: Credentials, max_results: int = 10) -> dict[str, Any]:
    max_results = max(1, min(50, int(max_results)))
    try:
        msgs = await asyncio.to_thread(_list_unread_sync, creds, max_results)
        return {"ok": True, "count": len(msgs), "messages": msgs}
    except HttpError as e:
        return {"ok": False, "error": f"Gmail HTTP {e.status_code}: {e.reason}"}
    except Exception as e:
        log.exception("gmail_list_failed")
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def _send_sync(creds: Credentials, to: str, subject: str, body: str) -> dict[str, Any]:
    svc = _gmail(creds)
    msg = MIMEText(body, "plain", "utf-8")
    msg["to"] = to
    msg["subject"] = subject
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    sent = svc.users().messages().send(userId="me", body={"raw": raw}).execute()
    return {"id": sent.get("id"), "thread_id": sent.get("threadId")}


async def gmail_send(
    creds: Credentials, to: str, subject: str, body: str
) -> dict[str, Any]:
    try:
        result = await asyncio.to_thread(_send_sync, creds, to, subject, body)
        return {"ok": True, "sent": result, "to": to, "subject": subject}
    except HttpError as e:
        return {"ok": False, "error": f"Gmail HTTP {e.status_code}: {e.reason}"}
    except Exception as e:
        log.exception("gmail_send_failed")
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


# ─── Calendar ───────────────────────────────────────────────────

def _list_upcoming_sync(
    creds: Credentials, days: int, max_results: int
) -> list[dict[str, Any]]:
    svc = _calendar(creds)
    now = datetime.now(timezone.utc)
    end = now + timedelta(days=days)
    resp = svc.events().list(
        calendarId="primary",
        timeMin=now.isoformat(),
        timeMax=end.isoformat(),
        singleEvents=True,
        orderBy="startTime",
        maxResults=max_results,
    ).execute()
    out = []
    for e in resp.get("items", []):
        start = e.get("start", {})
        end_ = e.get("end", {})
        out.append({
            "id": e.get("id"),
            "title": e.get("summary", "(no title)"),
            "start": start.get("dateTime") or start.get("date"),
            "end": end_.get("dateTime") or end_.get("date"),
            "location": e.get("location"),
            "link": e.get("htmlLink"),
        })
    return out


async def calendar_list_upcoming(
    creds: Credentials, days: int = 7, max_results: int = 20
) -> dict[str, Any]:
    days = max(1, min(60, int(days)))
    max_results = max(1, min(50, int(max_results)))
    try:
        events = await asyncio.to_thread(_list_upcoming_sync, creds, days, max_results)
        return {"ok": True, "count": len(events), "events": events}
    except HttpError as e:
        return {"ok": False, "error": f"Calendar HTTP {e.status_code}: {e.reason}"}
    except Exception as e:
        log.exception("calendar_list_failed")
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def _parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _create_event_sync(
    creds: Credentials,
    title: str,
    start: str,
    end: str | None,
    description: str | None,
    location: str | None,
) -> dict[str, Any]:
    tz = settings.app_tz
    start_dt = _parse_iso(start)
    end_dt = _parse_iso(end) if end else start_dt + timedelta(hours=1)
    if start_dt.tzinfo is None:
        start_dt = start_dt.replace(tzinfo=ZoneInfo(tz))
    if end_dt.tzinfo is None:
        end_dt = end_dt.replace(tzinfo=ZoneInfo(tz))

    svc = _calendar(creds)
    body: dict[str, Any] = {
        "summary": title,
        "start": {"dateTime": start_dt.isoformat(), "timeZone": tz},
        "end": {"dateTime": end_dt.isoformat(), "timeZone": tz},
    }
    if description:
        body["description"] = description
    if location:
        body["location"] = location

    return svc.events().insert(calendarId="primary", body=body).execute()


async def calendar_create_event(
    creds: Credentials,
    title: str,
    start: str,
    end: str | None = None,
    description: str | None = None,
    location: str | None = None,
) -> dict[str, Any]:
    try:
        result = await asyncio.to_thread(
            _create_event_sync, creds, title, start, end, description, location
        )
        return {
            "ok": True,
            "event_id": result.get("id"),
            "title": result.get("summary"),
            "start": result.get("start", {}).get("dateTime"),
            "end": result.get("end", {}).get("dateTime"),
            "link": result.get("htmlLink"),
        }
    except HttpError as e:
        return {"ok": False, "error": f"Calendar HTTP {e.status_code}: {e.reason}"}
    except ValueError as e:
        return {"ok": False, "error": f"Sai format ISO datetime: {e}"}
    except Exception as e:
        log.exception("calendar_create_failed")
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}
