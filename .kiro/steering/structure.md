# Structure and architecture

```
backend/            FastAPI, Python 3.12, runs only in Docker
  app/
    main.py         app factory, CORS, router wiring
    config.py       settings from environment variables
    schemas.py      the API contract (Pydantic). Mirrored by frontend/lib/types.ts
    store.py        file-backed job store, one folder per job
    services.py     every job operation. Routes, the agent and the MCP server all call this
    geometry/       load, repair, measure, orient, transform
    risks/          one module per check; engine.py runs them all
    planning/       settings recommender, slicer wrapper, materials, strategies
    profiles/       printers.json, materials.json and the loaders
    savings/        filler detection, cut tool
    plate/          multi-part layout
    agent/          Claude tool-use agent
    mcp_server.py   MCP server (stdio)
    routes/         thin HTTP layer
  tests/
frontend/           Next.js 15 + React Three Fiber
samples/            test models, one per risk type
docs/               diagrams
.kiro/              steering, specs, hooks, MCP settings
```

## Layering
`routes` and `agent` and `mcp_server` are thin. They validate input, call `services`, and shape output.
All behaviour lives in `services` and below. Do not copy logic into a route or a tool.

## Data
- Units: mm, mm², mm³, g, s. Build direction is +Z.
- The stored mesh keeps its original frame. A 3x3 rotation in the job settings plus "drop to the bed" gives
  the printed position. Risk face indices always refer to the stored mesh.
- Every result carries `settings_hash`. The UI marks a result stale when it differs from the job's hash.
- `Job.version` rises on each save. Saving an older copy raises a conflict. Slow steps save through
  `store.update`, which applies results to the latest version.
