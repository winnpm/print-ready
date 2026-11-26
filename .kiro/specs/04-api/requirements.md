# Requirements: API, jobs and workspaces

## Introduction
Specs 01 to 03 are libraries. This spec puts them behind an HTTP API that the web app (spec 05), the chat assistant
and the MCP server can all use. A "job" is one uploaded part with its settings and results. There are no
accounts: each browser gets a private workspace. The API must be safe to host publicly for the judging period.

## Glossary
- **Workspace:** an anonymous container for jobs and custom profiles, identified by a secret token.
- **Job:** one part: the uploaded file, the repaired mesh, its settings, context, and results.
- **Result:** a risk report, orientation list, recommendation, estimate or toolpath. Each carries the settings
  hash it was computed for.
- **Stale:** a result whose settings hash differs from the job's current one.

## Requirements

### Requirement 1: Private workspaces without accounts
**User story:** As a visitor, I want to try the app without signing up, and know nobody else can see my parts.

1. WHEN a browser asks for a workspace THEN the API SHALL create one and return a random token (at least 128 bits).
2. Every other endpoint, apart from health and the profile list, SHALL require `Authorization: Bearer <token>`
   (or `?token=` on GET downloads) and SHALL answer 401 without a valid one.
3. Tokens SHALL be stored only as hashes.
4. A job or custom profile in another workspace SHALL answer 404, the same as one that does not exist.
5. Workspaces unused for 30 days (configurable) SHALL be deleted with their jobs.
6. Creating workspaces SHALL be limited per client address (default 20 per hour).

### Requirement 2: Upload a part
1. `POST /api/jobs` with a model file SHALL load, repair and measure it (spec 01), store the original file and the
   repaired mesh, and return the job.
2. Errors from loading SHALL come back as 400 (413 when too large) with the plain message from spec 01.
3. A workspace SHALL hold at most 30 jobs (configurable); a further upload SHALL answer 409 saying to delete one.
4. Uploads SHALL be limited per workspace (default 60 per hour); over the limit SHALL answer 429.
5. The new job SHALL start with the default printer and material, the orientation from the file, and a risk scan.

### Requirement 3: Read, list and delete
1. `GET /api/jobs` SHALL list the workspace's jobs, newest first, with name, size, worst risk and when it changed.
2. `GET /api/jobs/{id}` SHALL return the job: file name, stats, units guess, repair report, settings, context, the
   latest results, which results are stale, readiness, and version.
3. `DELETE /api/jobs/{id}` SHALL remove the job and all its files.
4. `GET /api/jobs/{id}/mesh` SHALL return the mesh for the viewer as binary (float32 positions, uint32 indices).
   WHEN the mesh has more than 300,000 triangles THEN it SHALL return a simplified copy, and every risk SHALL also
   carry the matching face indices for that copy.

### Requirement 4: Change settings and context
1. `PATCH /api/jobs/{id}/settings` SHALL accept any subset of the print settings, validate them (spec 03) and return
   the job with a new settings hash.
2. `PATCH /api/jobs/{id}/context` SHALL accept the part's use, environment, priorities and whether it must bend.
3. Writes SHALL carry the job version they were based on. WHEN it is older than the stored version THEN the API
   SHALL answer 409 and leave the job unchanged.
4. Results computed for an older settings hash SHALL be kept but marked stale, not deleted.
5. `POST /api/jobs/{id}/scale` with a factor SHALL rescale the stored mesh, re-measure it and clear its results.

### Requirement 5: Run the planning steps
1. `POST /api/jobs/{id}/analyze` SHALL run the risk scan for the current settings and store it.
2. `GET /api/jobs/{id}/orientations` SHALL return the orientation candidates (spec 03); applying one is a settings
   change of `rotation`.
3. `POST /api/jobs/{id}/recommend` SHALL run the recommender and apply the recommended settings; the reasons SHALL be
   stored with the job and returned.
4. `POST /api/jobs/{id}/slice` SHALL slice with the current settings and store the estimate and toolpath.
5. `GET /api/jobs/{id}/toolpath` SHALL return the binary toolpath; `GET /api/jobs/{id}/gcode` SHALL download the
   G-code with a file name based on the part's name.
6. A slow step SHALL save its result onto the newest version of the job, so a settings change made while it ran is
   not lost; the result is then stale if the settings changed.
7. Only one slice SHALL run per job at a time; a second request while one runs SHALL answer 409.
8. Slicing SHALL be limited per workspace (default 60 per hour).

### Requirement 6: Readiness
1. Each job SHALL report readiness: whether the model loaded cleanly, whether there are critical risks, whether the
   settings have been reviewed (recommended or edited), and whether a fresh estimate exists.
2. The job SHALL be "ready to print" WHEN the model is fine, there are no critical risks, and the estimate is fresh.

### Requirement 7: Profiles
1. `GET /api/profiles` SHALL list built-in printers and materials, plus the workspace's custom ones when a token
   is sent.
2. `POST /api/profiles/printers` and `POST /api/profiles/materials` SHALL add a custom profile (spec 03) and return it
   with the fields that were filled in.
3. Material prices and the currency label SHALL be editable per workspace.

### Requirement 8: One service layer
1. Every operation above SHALL live in `services.py`. Routes SHALL only parse input, call a service and shape the
   reply, so the chat assistant and the MCP server can call the same services.
2. Errors SHALL use one shape: `{"detail": "<plain message>"}`.
