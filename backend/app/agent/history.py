"""The conversation for one part, kept in the part's folder (chat.json), so deleting the part deletes it too.

Only what the user sees is stored: their messages, the assistant's text, and one line per tool call.
"""
from __future__ import annotations

import json
import os
import tempfile
import time
from typing import Any, Literal

from pydantic import BaseModel, Field

from .. import services

FILE = "chat.json"


class ToolLine(BaseModel):
    name: str
    summary: str
    is_error: bool = False


class Entry(BaseModel):
    role: Literal["user", "assistant"]
    text: str = ""
    tools: list[ToolLine] = Field(default_factory=list)
    error: str | None = None
    at: float = Field(default_factory=time.time)


def load(job_id: str) -> list[Entry]:
    path = services.store.path(job_id, FILE)
    if not path.exists():
        return []
    return [Entry.model_validate(e) for e in json.loads(path.read_text())]


def save(job_id: str, entries: list[Entry]) -> None:
    path = services.store.path(job_id, FILE)
    if not path.parent.exists():
        return  # the part was deleted during the turn
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".chat-", suffix=".json")
    with os.fdopen(fd, "w") as fh:
        json.dump([e.model_dump() for e in entries], fh)
    os.replace(tmp, path)


def append(job_id: str, *new: Entry) -> None:
    save(job_id, [*load(job_id), *new])


def clear(job_id: str) -> None:
    services.store.path(job_id, FILE).unlink(missing_ok=True)


def model_messages(entries: list[Entry], limit: int) -> list[dict[str, Any]]:
    """The last `limit` entries as Anthropic messages: alternating roles, starting with the user."""
    picked = entries[-limit:] if limit > 0 else []
    out: list[dict[str, Any]] = []
    for e in picked:
        text = e.text.strip()
        if e.role == "assistant" and e.tools:
            done = "; ".join(t.summary for t in e.tools)
            text = f"{text}\n\n[Steps taken: {done}]".strip()
        if e.role == "assistant" and e.error:
            text = f"{text}\n\n[This reply was cut short: {e.error}]".strip()
        if not text:
            continue
        if out and out[-1]["role"] == e.role:
            out[-1]["content"] += "\n\n" + text
        else:
            out.append({"role": e.role, "content": text})
    while out and out[0]["role"] != "user":
        out.pop(0)
    return out
