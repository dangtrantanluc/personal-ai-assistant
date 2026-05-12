from __future__ import annotations

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from app.browser import BrowserManager
from app.config import settings
from app.tools.browse import browse
from app.tools.fetch_text import fetch_text
from app.tools.read_article import read_article
from app.tools.screenshot import screenshot

router = APIRouter()


def _auth(x_service_token: str | None = Header(default=None)) -> None:
    if x_service_token != settings.service_token:
        raise HTTPException(status_code=403, detail="bad service token")


class UrlReq(BaseModel):
    url: str = Field(..., description="URL absolute với scheme http(s)")
    site: str | None = Field(None, description="Tên storage_state để reuse cookies")


class FetchReq(UrlReq):
    selector: str | None = None


class ShotReq(UrlReq):
    full_page: bool = False


class BrowseReq(BaseModel):
    task: str = Field(..., description="Mô tả task tự nhiên cho browser agent (tiếng Việt OK)")
    max_steps: int | None = Field(None, ge=1, le=30)
    site: str | None = Field(None, description="Tên storage_state để reuse cookies")
    use_vision: bool | None = Field(None, description="Bật vision (screenshot mỗi step) — tốn token gấp 10x")


@router.post("/read-article", dependencies=[Depends(_auth)])
async def _read_article(req: UrlReq) -> dict:
    return await read_article(url=req.url, site=req.site)


@router.post("/fetch-text", dependencies=[Depends(_auth)])
async def _fetch_text(req: FetchReq) -> dict:
    return await fetch_text(url=req.url, selector=req.selector, site=req.site)


@router.post("/screenshot", dependencies=[Depends(_auth)])
async def _screenshot(req: ShotReq) -> dict:
    return await screenshot(url=req.url, full_page=req.full_page, site=req.site)


@router.post("/browse", dependencies=[Depends(_auth)])
async def _browse(req: BrowseReq) -> dict:
    return await browse(
        task=req.task,
        max_steps=req.max_steps,
        site=req.site,
        use_vision=req.use_vision,
    )


@router.get("/sites", dependencies=[Depends(_auth)])
async def _sites() -> dict:
    return {"sites": BrowserManager.list_sites()}


@router.get("/health")
async def _health() -> dict:
    return {"ok": True, "browser_ready": BrowserManager._browser is not None}
