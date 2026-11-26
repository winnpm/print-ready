# Design: API, jobs and workspaces

## Modules (`backend/app/`)
| File | Holds |
|---|---|
| `db.py` | SQLite (`$DATA_DIR/printready.db`): workspaces (token hash, created, last seen, currency, price overrides), custom profiles, job index |
| `auth.py` | `workspace` dependency: token from header or `?token=`; 401 otherwise; updates last seen |
| `limits.py` | in-memory sliding-window rate limits (per workspace, per client address) |
| `store.py` | file store: one folder per job, `job.json` with version, mesh files, results; per-job locks |
| `jobs.py` | the `Job` model and readiness |
| `services.py` | every operation; raises `NotFound`, `Conflict`, `BadRequest`, `TooMany` |
| `routes/workspace.py`, `routes/jobs.py`, `routes/profiles.py` | thin HTTP layer |
| `main.py` | app, CORS, error mapping, router wiring, cleanup on start |

## Storage layout
```
$DATA_DIR/
  printready.db
  jobs/<job_id>/
    original.<ext>   the upload, untouched
    mesh.stl         repaired mesh in mm (face order is the reference for every risk)
    view.bin         mesh for the viewer (simplified when > 300k triangles)
    view-map.npy     view face -> mesh face, only when simplified
    job.json         the Job (settings, context, results, version)
    part.gcode       last slice
    toolpath.bin     last toolpath
```
`job.json` is written to a temporary file and renamed, so a crash never leaves half a file.

## Job model
`Job(job_id, workspace_id, name, filename, source_format, created, updated, version, stats, units, repair,
settings, context, settings_reviewed, model_key, results: {risks, orientations, recommendation, estimate,
toolpath_hash}, readiness)`. `model_key` is the SHA-256 of `mesh.stl`, so the settings hash changes when the
mesh is rescaled. `stale` is derived: every result whose `settings_hash` differs from the job's.

## Concurrency
- Each write sends `version`. `store.save(job)` takes the job's lock, re-reads the stored version, and raises
  `Conflict` when the caller's is older; otherwise increments and writes.
- Slow steps (analyze, slice, recommend, orientations) read the job, release the lock while working, then call
  `store.update(job_id, fn)` which re-reads the newest version and applies `fn` (attach the result). The result keeps
  its own settings hash, so it shows as stale if the settings moved on.
- A per-job "slicing" flag in memory rejects a second slice with 409.

## Viewer mesh and face map
`view.bin`: little-endian `uint32 n_vertices, uint32 n_faces`, then float32 positions, then uint32 indices. For big
meshes the simplified copy's faces are mapped to the nearest original face centroid (`scipy.spatial.cKDTree`);
a risk's `display_face_indices` are the view faces whose mapped face is in the risk. Small meshes: the view is the
mesh, and the two lists are the same.

## Rate limits and quotas (env-configurable)
| Limit | Default |
|---|---|
| Workspaces per client address per hour | 20 |
| Uploads per workspace per hour | 60 |
| Slices per workspace per hour | 60 |
| Jobs per workspace | 30 |
| Upload size | 100 MB |
| Idle workspace expiry | 30 days |
The client address is the socket peer, or the first `X-Forwarded-For` hop only when `TRUST_PROXY=1`.

## Errors
| Exception | HTTP |
|---|---|
| `GeometryError` (spec 01), `BadRequest`, Pydantic validation | 400 / 422 |
| `TooLarge` | 413 |
| missing or bad token | 401 |
| `NotFound` (incl. other workspace) | 404 |
| `Conflict` (version, quota, slice running) | 409 |
| `TooMany` | 429 |
All return `{"detail": "..."}` in plain language.

## Testing
- API tests with FastAPI's `TestClient`, each in a fresh data folder: every endpoint's happy path; 401 without a
  token; 404 across workspaces; 409 on an old version and on a second slice; 413 and 429; stale marking after a
  settings change; a slow step saving onto a newer version (simulated by changing settings between read and
  update); delete removes the folder; workspace expiry; the viewer mesh round-trips and face maps point at the
  right risk area on a simplified mesh.
- Property test: any valid settings PATCH sequence leaves a job that reloads identically, and the version always
  rises by one per accepted write.
