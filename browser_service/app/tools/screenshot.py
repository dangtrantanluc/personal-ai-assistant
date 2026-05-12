from __future__ import annotations

import base64

from playwright.async_api import TimeoutError as PWTimeout

from app.browser import BrowserManager
from app.config import settings


async def screenshot(
    url: str,
    full_page: bool = False,
    site: str | None = None,
) -> dict:
    """Screenshot 1 URL, trả PNG base64. Cap 2MB để tránh Telegram reject."""

    async with BrowserManager.context(site=site) as ctx:
        page = await ctx.new_page()
        try:
            await page.goto(
                url,
                wait_until=settings.nav_wait_until,
                timeout=settings.default_timeout_ms,
            )
        except PWTimeout as e:
            return {"ok": False, "error": f"timeout: {e}", "url": url}
        except Exception as e:
            return {"ok": False, "error": f"{type(e).__name__}: {e}", "url": url}

        png = await page.screenshot(full_page=full_page, type="png")
        if len(png) > 2_000_000:
            return {
                "ok": False,
                "error": f"screenshot too large: {len(png)} bytes (max 2MB)",
                "url": url,
            }

        b64 = base64.b64encode(png).decode()
        return {
            "ok": True,
            "url": url,
            "image_base64": b64,
            "size_bytes": len(png),
            "full_page": full_page,
        }
