# Tasks: MCP server

- [x] 1. `mcp_server.py`: temporary data folder (removed on exit), path checks, purpose reading. _Requirements: 4, 1.2_
- [x] 2. Tools `list_models`, `list_profiles`, `check_model` (with `orient`); each check's part is deleted afterwards. _Requirements: 1, 2, 3_
- [x] 3. `.kiro/settings/mcp.json`. _Requirements: 5_
- [x] 4. Tests: 19 direct (incl. `..`, a symbolic link out of the folder, a `.txt` file) and one real stdio round trip. _Requirements: all_
- [x] 5. The exact command in `mcp.json`, started from the repo root by an MCP client on the host: tools listed,
      22 model files visible (the samples twice: bundled and in the mounted project), and a check of the thin-wall
      box gives 25.0 min and 5.79 g, the same as the web app and the assistant.
- [ ] 6. In the Kiro IDE: open the `PrintReady` folder as the workspace (the server is defined there), check that
      `printready` shows as connected, and ask Kiro to check a sample. Not done from here.
