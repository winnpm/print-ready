# Design: Chat assistant

## Modules
| File | Holds |
|---|---|
| `app/agent/prompt.py` | the system prompt and the per-turn state snapshot |
| `app/agent/tools.py` | tool definitions (Pydantic input models give the JSON schemas) and `run_tool` |
| `app/agent/runner.py` | the turn loop: model call, tool calls, events; error mapping |
| `app/agent/history.py` | conversation storage in the job folder (`chat.json`), trimming |
| `app/routes/chat.py` | `GET/DELETE /api/jobs/{id}/chat`, `POST /api/jobs/{id}/chat` (Server-Sent Events) |
| `frontend/components/chat/ChatPanel.tsx` | messages, tool lines, composer, suggestions |
| `frontend/lib/chat.ts` | SSE client (POST with fetch and a stream reader) |

## Model and client
- Model `claude-haiku-5-5` by default (`CLAUDE_MODEL`): the cheapest current tier, about 20 times cheaper than
  `claude-sonnet-5-5`, which can be set instead if answers are not good enough. `max_tokens` 800.
- `cache_control: {"type": "ephemeral"}` on every call, so the unchanging system prompt and tools are cached.
- Rough cost per message (3 rounds, about 15k input and 1k output tokens): Haiku 5.5 well under 1 cent; Sonnet 5.5
  about 4 cents. At the default daily cap of 150 messages, Sonnet's worst case is about 6 USD a day.
- The Anthropic client is created once from `ANTHROPIC_API_KEY`. `runner.py` takes the client as a parameter, so
  tests pass a fake client with scripted replies and no network.
- Streaming: `client.messages.stream(...)`; text deltas are forwarded as they arrive; the final message gives the
  tool-use blocks.

## Turn loop
```
history (last 20) + state snapshot + user message
  -> stream model reply -> text deltas -> SSE "text"
  -> tool_use blocks? for each: SSE "tool_start", run_tool, SSE "tool_done" (summary, is_error)
     -> append tool results, loop (max 8 rounds)
  -> SSE "done" {changed, job_version}
```
- The snapshot goes in the user message as a `<part_state>` block, so the system prompt stays the same between
  turns (cacheable) and the model sees the current state each turn.
- Messages saved to `chat.json` are the user text, assistant text and one-line tool summaries (what the UI shows).
  Full tool inputs and results are kept only for the running turn.
- A turn holds the part's busy flag (`chat`), separate from slicing, so the user can still use the cards.

## Tools
Each tool loads the job fresh, calls a service, and returns `ToolOutcome(result, summary, is_error, changed)`.
| Tool | Service | Changes the part |
|---|---|---|
| `get_part_overview` | `get_job` | no |
| `check_risks` | `analyze` | results only |
| `find_orientations` | `orientations` | results only |
| `apply_orientation(index)` | `update_settings(rotation)` then `analyze` | yes |
| `update_part_context(use, environment, priorities, flexible)` | `update_context` | yes |
| `update_settings(changes..., reason)` | `update_settings` then `analyze` | yes |
| `recommend_settings` | `recommend` | yes |
| `rank_materials` | `recommend.rank_materials` (read-only) | no |
| `estimate_print` | `slice_job` | results only |
| `scale_model(factor, user_confirmed)` | `scale` | yes |
`run_tool` validates input with the Pydantic model, maps `BadRequest`, `NotFound`, `Conflict` and `TooMany` to
error results, and catches anything else as "this step failed unexpectedly" (logged with the traceback). It never
raises. Versions: tools read the newest version and save on it, so a card edit during the turn is not lost.

## Limits
`ASSISTANT_PER_HOUR` (10, per workspace), `ASSISTANT_PER_WORKSPACE_DAY` (20), `ASSISTANT_PER_DAY` (150, whole
server), `ASSISTANT_MAX_ROUNDS` (5), `ASSISTANT_MAX_TOKENS` (800), `ASSISTANT_HISTORY` (10). The daily counters use
the same sliding-window limiter with a 24-hour window. When the model still asks for tools after the last round,
one more call is made with `tool_choice: none`, so the reply ends with a summary instead of stopping mid-way.

## Errors
| Cause | Message |
|---|---|
| no key | 503 "The assistant is switched off on this server." |
| `RateLimitError`, `OverloadedError` (429, 529) | "The assistant is busy right now. Try again in a minute." |
| `APITimeoutError`, `APIConnectionError` | "The assistant could not be reached. Try again." |
| other `APIStatusError` | "The assistant had a problem (code N). Try again." |
Errors during streaming arrive as an SSE `error` event; the text already shown and any changes already made stay.

## Testing
- A fake client that replays scripted turns (text, tool_use, text).
- Tests: a turn that calls `update_settings` changes the job and emits `tool_start`, `tool_done`, `text`, `done`
  with `changed: true`; invalid tool input becomes an error result and the loop continues; the round limit stops a
  model that keeps calling tools; `scale_model` without `user_confirmed` is refused; history is saved, trimmed to
  10 for the model, and cleared; no key gives 503; each Anthropic error gives its message and keeps history;
  a second turn while one runs gives 409; per-workspace and daily limits give 429; another workspace's part gives
  404; the API key never appears in any response or saved file.
- Property test: `run_tool` returns (never raises) for random JSON inputs to every tool.
- One live test against the real API runs only when `ANTHROPIC_API_KEY` is set (skipped otherwise).
- Frontend: Vitest for the SSE parser; the Playwright smoke test checks the "switched off" message when no key is set.
