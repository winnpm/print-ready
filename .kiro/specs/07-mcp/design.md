# Design: MCP server

## Shape
```
Kiro ──stdio──> docker compose run --rm -T --no-deps -v ./:/work:ro backend python -m app.mcp_server
                  │ list_models · list_profiles · check_model
                  ▼
           services (upload, update_context, update_settings, recommend, orientations, analyze, slice_job)
```
One module, `backend/app/mcp_server.py`, on the MCP Python SDK's `FastMCP` (pinned `mcp==1.30.0`).

## Decisions
- **Temporary data folder.** `DATA_DIR` is set to a fresh temporary folder before `app` is imported (the store and
  database read it at import), and removed on exit. Each server process makes one workspace for itself.
- **Through the services.** `check_model` uploads the file into that workspace with `services.upload`, then calls
  the same functions the web app's buttons call, in the same order: context, printer and material, recommend,
  (orientations and the best one), check, slice. Results are shaped with the assistant's `risks_of`, `estimate_of`
  and `status_of`, so all three front ends describe a part the same way.
- **Allowed folders** from `MCP_MODEL_ROOTS` (default `/srv/samples:/work`). Paths are resolved with symbolic links
  followed before the check, so `..` and links cannot escape.
- **Purpose reading** is a small keyword table (for example "outdoor", "balcony", "garden" -> outdoors; "car", "hot",
  "dashboard" -> hot; "bracket", "hook", "holds", "kg", "load" -> load-bearing; "bend", "flexible", "phone case" ->
  must bend). It is deterministic and needs no model; the result says how it was read, so the IDE's own model can
  correct it by calling again.
- **Errors** are returned as tool errors with the plain message from the service (unknown profile, bad file, path
  refused).

## Testing
- Direct calls: a sample with an overhang; purpose "outdoor bracket" picks an outdoor material and load-bearing
  settings; unknown printer lists valid ids; `estimate=false` skips the slicer; `orient=true` turns the tall pin
  so the tipping warning goes; refused paths (`/etc/passwd`, `../`, a symbolic link out of the folder, a `.txt` file).
- One stdio round trip with the SDK's client, starting the real server process: tools listed, `check_model` works.
