# Design: Geometry

## Modules (`backend/app/geometry/`)
| File | Responsibility |
|---|---|
| `errors.py` | `UnsupportedFormat`, `EmptyModel`, `CorruptFile`, `TooLarge`, `BadRotation`. Each carries a user-facing message |
| `load.py` | `load_model(filename, data) -> LoadedModel(mesh, source_format, units_known)` |
| `repair.py` | `repair(mesh) -> (mesh, RepairReport)` |
| `measure.py` | `measure(mesh) -> MeshStats` and `guess_units(size) -> UnitsGuess` |
| `transform.py` | `placed(mesh, rotation) -> mesh`, `scaled(mesh, k) -> mesh`, `check_rotation(R)` |

Types shared with the API live in `app/schemas.py`: `MeshStats`, `RepairReport`, `UnitsGuess`, `Units`.

## Decisions
- **trimesh for mesh formats.** It reads STL, 3MF and OBJ, and gives repair primitives. 3MF and OBJ scenes are
  concatenated into one mesh.
- **STEP via OpenCascade (`OCP`).** Read with `STEPControl_Reader`, tessellate with `BRepMesh_IncrementalMesh`
  (linear deflection 0.05 mm, angular 0.3 rad), collect triangles per face. Orientation of reversed faces is
  respected. Runs in-process for now. If it proves unstable on large files, move it to a worker process.
- **Sniff before parse.** The first bytes are checked against the extension: binary STL length must equal
  `84 + 50 * n_triangles`, ASCII STL starts with `solid`, 3MF is a zip, STEP starts with `ISO-10303-21`.
  A mismatch is `CorruptFile`.
- **Repair is conservative.** Merge vertices (tolerance 1e-6 relative to size), drop degenerate and duplicate
  faces, fix winding and normals, fill holes with at most 20 boundary edges. Nothing is deleted that has
  area. The report counts each action.
- **Units are a hint.** `guess_units` looks only at the largest bounding-box dimension, using the bands in
  the requirements. The caller decides whether to scale.
- **Placement** applies R about the centroid, then translates so min z = 0 and the xy bounding-box centre
  is at the origin. Pure function, no mutation.
- **Bodies** are connected components of the face adjacency graph.

## Errors
Every error derives from `GeometryError(message)`. Routes map them to HTTP 400 (413 for `TooLarge`).

## Testing
- Example tests: each format loads; a mismatched extension is refused; a cube measures 1000 mm³ at 10 mm;
  a mesh with a duplicate face is repaired; a mesh with a hole is filled; unit bands.
- Property tests (Hypothesis): for random proper rotations, volume and area are preserved and min z is 0
  after placement; scaling by k gives k³ volume; `repair` is idempotent; placement is idempotent for
  the identity rotation.
