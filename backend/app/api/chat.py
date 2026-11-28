"""Grounded follow-up chat endpoints (JSON + SSE streaming)."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from app.api.deps import get_advice_service
from app.models.chat import ChatRequest, ChatResponse
from app.services.advice import AdviceService

router = APIRouter(tags=["chat"])


@router.post("/chat", response_model=ChatResponse)
async def chat_followup(
    payload: ChatRequest,
    advice_service: AdviceService = Depends(get_advice_service),
) -> ChatResponse:
    """Answer a family clean-air follow-up grounded in curated KB and optional search."""
    return await advice_service.answer_chat(payload)


@router.post("/chat/stream")
async def chat_followup_stream(
    payload: ChatRequest,
    advice_service: AdviceService = Depends(get_advice_service),
) -> StreamingResponse:
    """Stream SSE chat events (metadata, chunk, done) supporting client abort/stop."""

    async def event_generator() -> AsyncIterator[str]:
        async for event in advice_service.stream_chat(payload):
            event_name = event["event"]
            data_json = json.dumps(event["data"], ensure_ascii=False)
            yield f"event: {event_name}\ndata: {data_json}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
