"""The assistant: conversation history, clearing it, and a turn streamed as Server-Sent Events."""
from __future__ import annotations

import json
from collections.abc import Iterator

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field

from .. import services
from ..agent import history, runner
from ..auth import workspace
from ..db import Workspace
from ..limits import (ASSISTANT_MAX_CHARS, ASSISTANT_PER_DAY, ASSISTANT_PER_HOUR, ASSISTANT_PER_WORKSPACE_DAY,
                      day_limiter, limiter)

router = APIRouter(prefix="/api/jobs/{job_id}/chat")
OFF = "The assistant is switched off on this server."


class ChatBody(BaseModel):
    message: str = Field(min_length=1, max_length=ASSISTANT_MAX_CHARS)


def _sse(event: dict) -> str:
    return f"event: {event['type']}\ndata: {json.dumps(event, separators=(',', ':'))}\n\n"


@router.get("")
def get_chat(job_id: str, ws: Workspace = Depends(workspace)) -> dict:
    services.get_job(ws, job_id)
    return {"entries": [e.model_dump() for e in history.load(job_id)],
            "enabled": runner.default_client() is not None}


@router.delete("", status_code=204)
def clear_chat(job_id: str, ws: Workspace = Depends(workspace)) -> Response:
    services.get_job(ws, job_id)
    history.clear(job_id)
    return Response(status_code=204)


@router.post("")
def chat(job_id: str, body: ChatBody, ws: Workspace = Depends(workspace)) -> StreamingResponse:
    services.get_job(ws, job_id)  # 404 for someone else's part, before anything is spent
    client = runner.default_client()
    if client is None:
        raise HTTPException(503, OFF)
    message = body.message.strip()
    if not message:
        raise services.BadRequest("Write a message first.")
    busy = f"{job_id}chat"
    services.store.start(busy, "answered")  # 409 while a reply is running, before any limit is used up
    try:
        limiter.hit(f"chat:{ws.id}", ASSISTANT_PER_HOUR, "messages to the assistant")
        day_limiter.hit(f"chat-day:{ws.id}", ASSISTANT_PER_WORKSPACE_DAY, "messages to the assistant today")
        day_limiter.hit("chat-day:all", ASSISTANT_PER_DAY, "messages to the assistant on this server today")
    except Exception:
        services.store.finish(busy)
        raise

    def events() -> Iterator[str]:
        try:
            for event in runner.run_turn(ws, job_id, message, client):
                yield _sse(event)
        finally:
            services.store.finish(busy)

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
