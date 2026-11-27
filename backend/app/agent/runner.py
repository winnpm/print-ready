"""One assistant turn: stream Claude's reply, run the tools it asks for, and report events as they happen.

The client is passed in, so tests use a scripted fake and no network.
"""
from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from typing import Any

import anthropic

from .. import services
from ..db import Workspace
from ..limits import ASSISTANT_HISTORY, ASSISTANT_MAX_ROUNDS, ASSISTANT_MAX_TOKENS
from . import history
from .prompt import SYSTEM, user_turn
from .tools import SPECS, run_tool, snapshot

log = logging.getLogger(__name__)
Event = dict[str, Any]

_client: anthropic.Anthropic | None = None


def default_client() -> anthropic.Anthropic | None:
    """The Anthropic client from ANTHROPIC_API_KEY, or None when the assistant is switched off."""
    global _client
    if not services.SETTINGS.anthropic_api_key:
        return None
    if _client is None:
        _client = anthropic.Anthropic(api_key=services.SETTINGS.anthropic_api_key, max_retries=2, timeout=60.0)
    return _client


def explain(exc: Exception) -> str:
    """A plain message for an Anthropic API failure. Never includes the key or the raw response."""
    if isinstance(exc, anthropic.APIStatusError):
        if exc.status_code in (429, 529):
            return "The assistant is busy right now. Try again in a minute."
        if exc.status_code in (401, 403):
            return "The assistant is not set up correctly on this server."
        return f"The assistant had a problem (code {exc.status_code}). Try again."
    if isinstance(exc, (anthropic.APITimeoutError, anthropic.APIConnectionError)):
        return "The assistant could not be reached. Try again."
    return "The assistant had a problem. Try again."


def _block(b: Any) -> dict[str, Any]:
    """A content block as the API expects it back (thinking blocks keep their signature)."""
    return b.model_dump(mode="json", exclude_none=True)


def run_turn(ws: Workspace, job_id: str, message: str, client: Any) -> Iterator[Event]:
    """Yield events: text, tool_start, tool_done, then done or error. Saves the conversation at the end."""
    past = history.load(job_id)
    job = services.get_job(ws, job_id)
    messages = history.model_messages(past, ASSISTANT_HISTORY)
    messages.append({"role": "user", "content": user_turn(snapshot(ws, job), message)})
    user = history.Entry(role="user", text=message)
    reply = history.Entry(role="assistant")
    changed = ran_tools = False
    try:
        for round_no in range(ASSISTANT_MAX_ROUNDS + 1):
            last = round_no == ASSISTANT_MAX_ROUNDS
            kwargs: dict[str, Any] = {
                "model": services.SETTINGS.claude_model, "max_tokens": ASSISTANT_MAX_TOKENS, "system": SYSTEM,
                "tools": SPECS, "messages": messages, "cache_control": {"type": "ephemeral"},
            }
            if last:
                kwargs["tool_choice"] = {"type": "none"}  # out of rounds: answer with what is known
            with client.messages.stream(**kwargs) as stream:
                for delta in stream.text_stream:
                    if delta:
                        reply.text += delta
                        yield {"type": "text", "text": delta}
                final = stream.get_final_message()
            uses = [b for b in final.content if getattr(b, "type", None) == "tool_use"]
            messages.append({"role": "assistant", "content": [_block(b) for b in final.content]})
            if not uses or last:
                break
            results = []
            for use in uses:
                yield {"type": "tool_start", "name": use.name}
                outcome = run_tool(ws, job_id, use.name, use.input)
                ran_tools = True
                changed |= outcome.changed
                reply.tools.append(history.ToolLine(name=use.name, summary=outcome.summary, is_error=outcome.is_error))
                yield {"type": "tool_done", "name": use.name, "summary": outcome.summary, "is_error": outcome.is_error}
                results.append({"type": "tool_result", "tool_use_id": use.id, "is_error": outcome.is_error,
                                "content": json.dumps(outcome.result, separators=(",", ":"), default=str)})
            messages.append({"role": "user", "content": results})
            if reply.text and not reply.text.endswith("\n"):
                reply.text += "\n\n"
                yield {"type": "text", "text": "\n\n"}
        reply.text = reply.text.strip()
        yield {"type": "done", "changed": changed, "reload": ran_tools}
    except Exception as exc:  # the API failed part-way: keep what was said and done
        if not isinstance(exc, anthropic.APIError):
            log.exception("assistant turn failed on job %s", job_id)
        reply.error = explain(exc)
        reply.text = reply.text.strip()
        yield {"type": "error", "message": reply.error, "reload": ran_tools}
    finally:
        history.append(job_id, user, reply)
