# Tasks: Chat assistant

- [ ] 1. Config and limits: model, key, per-hour, per-day, rounds, tokens, history. _Requirements: 4.1, 5_
- [ ] 2. `history.py`: `chat.json`, append, trim, clear. _Requirements: 1.1, 1.2, 5.3_
- [ ] 3. `tools.py`: input models, the ten tools, `run_tool`. _Requirements: 2, 3.4_
- [ ] 4. `prompt.py`: system prompt and state snapshot. _Requirements: 1.3, 2.3, 6_
- [ ] 5. `runner.py`: streaming loop, round limit, error mapping, busy flag. _Requirements: 3.1, 3.2, 4, 5.2_
- [ ] 6. `routes/chat.py`: history, clear, SSE turn. _Requirements: 1, 3, 4_
- [ ] 7. Backend tests with the fake client, the property test, and the optional live test. _Requirements: all_
- [ ] 8. Frontend: SSE client, ChatPanel in the assistant slot, reload after changes, switched-off state. _Requirements: 3, 4.1_
- [ ] 9. Frontend tests and the smoke test update; run everything.
