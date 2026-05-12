from __future__ import annotations

from playwright.async_api import TimeoutError as PWTimeout

from app.browser import BrowserManager
from app.config import settings


async def fetch_text(
    url: str,
    selector: str | None = None,
    site: str | None = None,
) -> dict:
    """Lấy text từ URL. Có selector → chỉ text của element đầu tiên match.

    Useful cho lấy giá, header, breadcrumb cụ thể.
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

        if selector:
            try:
                locator = page.locator(selector).first
                text = await locator.text_content(timeout=5000)
            except Exception as e:
                return {
                    "ok": False,
                    "error": f"selector '{selector}' không match: {e}",
                    "url": url,
                }
        else:
            text = await page.evaluate("() => document.body.innerText")

        text = (text or "").strip()
        truncated = len(text) > settings.max_text_chars
        if truncated:
            text = text[: settings.max_text_chars]

        return {
            "ok": True,
            "url": url,
            "selector": selector,
            "text": text,
            "truncated": truncated,
        }
