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
- [ ] 10. With a real key (not done yet, no key on this machine):
  - run the live test: `docker compose run --rm backend pytest -q tests/test_assistant.py -k live`
  - check in the browser that replies stream word by word through Next's `/api` forwarding (the Playwright test
    replaces the API reply, so it does not cover the forwarding of a stream)
  - read a few answers for tone and for numbers that do not come from the tools
