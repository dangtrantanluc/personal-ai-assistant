"""HTTP client tới browser_service container.

Pattern: shared-secret token qua header `X-Service-Token`. Timeout dài (60s)
vì Playwright navigate có thể chậm trên trang nặng JS.
"""

from __future__ import annotations

from typing import Any

import httpx
import structlog

from app.config import settings

log = structlog.get_logger()


async def call_browser(endpoint: str, payload: dict[str, Any]) -> dict[str, Any]:
    if not settings.browser_service_url:
        return {"ok": False, "error": "browser_service chưa bật (BROWSER_SERVICE_URL trống)"}

    url = f"{settings.browser_service_url.rstrip('/')}{endpoint}"
    headers = {"X-Service-Token": settings.browser_service_token}

    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.post(url, json=payload, headers=headers)
        if resp.status_code >= 400:
            return {
                "ok": False,
                "error": f"browser_service HTTP {resp.status_code}: {resp.text[:200]}",
            }
        return resp.json()
    except httpx.ConnectError as e:
        log.warning("browser_service_unreachable", error=str(e))
        return {"ok": False, "error": "browser_service không kết nối được"}
    except httpx.TimeoutException:
        return {"ok": False, "error": "browser_service timeout (>60s)"}
    except Exception as e:
        log.exception("browser_service_error")
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}
