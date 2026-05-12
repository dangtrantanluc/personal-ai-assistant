"""Playwright lifecycle + persistent context per site.

Browser được start 1 lần ở lifespan, mỗi request mở context riêng (tránh chia sẻ
state giữa tasks). Nếu site có storage_state JSON ở `STORAGE_DIR/{site}.json`,
context được khởi tạo với cookies + localStorage đó.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator

import structlog
from playwright.async_api import Browser, BrowserContext, Playwright, async_playwright

from app.config import settings

log = structlog.get_logger()


class BrowserManager:
    _pw: Playwright | None = None
    _browser: Browser | None = None
    _xvfb_proc: subprocess.Popen | None = None

    @classmethod
    async def _start_xvfb(cls) -> None:
        """Spawn Xvfb để chạy Chromium headed trên container không có X server.

        Buộc dùng khi `BROWSER_HEADLESS=false` (site bot-detect headless).
        Image playwright/python:noble đã có sẵn Xvfb binary.
        """

        if not shutil.which("Xvfb"):
            log.warning("xvfb_not_found — headed mode sẽ fail")
            return

        display = os.environ.get("DISPLAY", ":99")
        cls._xvfb_proc = subprocess.Popen(
            [
                "Xvfb", display,
                "-screen", "0", "1280x800x24",
                "-ac",
                "+extension", "RANDR",
                "-nolisten", "tcp",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        os.environ["DISPLAY"] = display
        await asyncio.sleep(1)
        log.info("xvfb_started", display=display, pid=cls._xvfb_proc.pid)

    @classmethod
    async def start(cls) -> None:
        if not settings.headless:
            await cls._start_xvfb()

        cls._pw = await async_playwright().start()
        cls._browser = await cls._pw.chromium.launch(
            headless=settings.headless,
            args=[
                "--no-sandbox",
                "--disable-dev-shm-usage",
                "--disable-blink-features=AutomationControlled",
            ],
        )
        Path(settings.storage_dir).mkdir(parents=True, exist_ok=True)
        log.info("browser_started", headless=settings.headless)

    @classmethod
    async def stop(cls) -> None:
        if cls._browser:
            await cls._browser.close()
        if cls._pw:
            await cls._pw.stop()
        if cls._xvfb_proc:
            try:
                cls._xvfb_proc.terminate()
                cls._xvfb_proc.wait(timeout=5)
            except Exception:
                try:
                    cls._xvfb_proc.kill()
                except Exception:
                    pass
        log.info("browser_stopped")

    @classmethod
    @asynccontextmanager
    async def context(cls, site: str | None = None) -> AsyncIterator[BrowserContext]:
        if cls._browser is None:
            raise RuntimeError("browser not started")

        kwargs: dict = {
            "viewport": {"width": 1280, "height": 800},
            "user_agent": settings.user_agent,
            "locale": "vi-VN",
        }
        if site:
            state_path = Path(settings.storage_dir) / f"{site}.json"
            if state_path.exists():
                kwargs["storage_state"] = str(state_path)

        ctx = await cls._browser.new_context(**kwargs)
        ctx.set_default_timeout(settings.default_timeout_ms)
        try:
            yield ctx
        finally:
            await ctx.close()

    @classmethod
    async def save_state(cls, ctx: BrowserContext, site: str) -> Path:
        state = await ctx.storage_state()
        path = Path(settings.storage_dir) / f"{site}.json"
        path.write_text(json.dumps(state))
        log.info("storage_state_saved", site=site, path=str(path))
        return path

    @classmethod
    def list_sites(cls) -> list[str]:
        d = Path(settings.storage_dir)
        if not d.exists():
            return []
        return sorted(p.stem for p in d.glob("*.json"))
