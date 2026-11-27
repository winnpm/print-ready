# Tasks: Chat assistant

- [x] 1. Config and limits: model (Haiku 5.5 default), key, per-hour, per-day, rounds, tokens, history. _Requirements: 4.1, 5_
- [x] 2. `history.py`: `chat.json`, append, trim, clear. _Requirements: 1.1, 1.2, 5.3_
- [x] 3. `tools.py`: input models, the ten tools, `run_tool`, the state snapshot. _Requirements: 2, 3.4_
- [x] 4. `prompt.py`: system prompt (cacheable) and the per-turn user message with `<part_state>`. _Requirements: 1.3, 2.3, 6_
- [x] 5. `runner.py`: streaming loop, round limit with a final `tool_choice: none` call, error mapping. _Requirements: 3.1, 3.2, 4, 5.2_
- [x] 6. `routes/chat.py`: history, clear, SSE turn; the busy check comes before the limits, so a refused second
      message does not use up a limit. _Requirements: 1, 3, 4_
- [x] 7. Backend tests: 23 with a scripted fake Claude, the property test (`run_tool` never raises), and a live test
      that runs only with a key. Checked by removing the scale confirmation, saving history on errors, and the
      tool error catching in a read-only copy: each made its test fail. _Requirements: all_
- [x] 8. Frontend: SSE client, ChatPanel under the viewer, part reloads after tool calls, switched-off state. _Requirements: 3, 4.1_
- [x] 9. Frontend tests: 4 Vitest tests (parser, events split across network chunks, the 503 message) and 2 Playwright
      tests (switched off; a scripted reply streams in, shows the change, and the Walls box updates).
- [x] 10. With the real key (Claude Haiku 5.5):
  - The live test passes.
  - Streaming through Next's `/api` forwarding works: replies arrive in 33 to 120 chunks over 1 to 6 seconds.
  - Every number in three conversations matched the app's own values (time, grams, cost, score, area, angle, wall).
  - Found and fixed from the answers:
    - Overhangs stayed "needs support" warnings with supports on (a risk engine bug, spec 02 Requirement 8a).
    - Claude said "not ready to print" when the app said ready: the prompt now defines readiness, and every tool
      result carries the current `status`, because the state sent at the start of a turn goes out of date.
    - Claude called infill "the see-through pattern": the prompt now has a short glossary.
    - Claude added installation advice nobody asked for: the prompt now says to stay on printing.
