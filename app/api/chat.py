import json

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.loop import run_agent, run_agent_stream
from app.db.session import SessionLocal, get_session

router = APIRouter(prefix="/api", tags=["chat"])


class ChatRequest(BaseModel):
    text: str
    conversation_id: str | None = None


class ChatResponse(BaseModel):
    reply: str


@router.post("/chat", response_model=ChatResponse)
async def chat(req: ChatRequest, session: AsyncSession = Depends(get_session)) -> ChatResponse:
    reply = await run_agent(
        user_text=req.text,
        session=session,
        correlation_id=req.conversation_id,
        source="api",
    )
    return ChatResponse(reply=reply)


@router.post("/chat/stream")
async def chat_stream(req: ChatRequest):
    """Server-Sent Events stream — yield tool events + final delta.

    Format SSE: `event: <type>\\ndata: <json>\\n\\n`. Phase 5b chỉ 1 delta cuối,
    chưa stream tokens — defer Phase 5c.
    """

    async def gen():
        # Session riêng cho mỗi request stream (không share với HTTP request scope)
        async with SessionLocal() as session:
            try:
                async for event in run_agent_stream(
                    user_text=req.text,
                    session=session,
                    correlation_id=req.conversation_id,
                    source="api",
                ):
                    payload = json.dumps(event.get("data", {}), ensure_ascii=False)
                    yield f"event: {event['type']}\ndata: {payload}\n\n"
            except Exception as e:
                err = json.dumps({"message": f"{type(e).__name__}: {e}"}, ensure_ascii=False)
                yield f"event: error\ndata: {err}\n\n"

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
