from __future__ import annotations

import structlog
import trafilatura
from playwright.async_api import TimeoutError as PWTimeout

from app.browser import BrowserManager
from app.config import settings

log = structlog.get_logger()


async def read_article(url: str, site: str | None = None) -> dict:
    """Đọc 1 URL, extract main content qua trafilatura (fallback page.innerText).

    Trả `{ok, title, text, truncated, url}` hoặc `{ok: False, error}`.
    """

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

        title = await page.title()
        html = await page.content()

        try:
            extracted = trafilatura.extract(
                html,
                include_comments=False,
                include_tables=False,
                favor_recall=True,
            ) or ""
        except Exception as e:
            log.warning("trafilatura_failed", error=str(e))
            extracted = ""

        if not extracted:
            try:
                extracted = await page.evaluate("() => document.body.innerText")
            except Exception:
                extracted = ""

        text = (extracted or "").strip()
        truncated = len(text) > settings.max_text_chars
        if truncated:
            text = text[: settings.max_text_chars]

        return {
            "ok": True,
            "url": url,
            "title": title,
            "text": text,
            "truncated": truncated,
            "char_count": len(text),
        }
