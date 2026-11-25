# Design: Risk engine

## Modules (`backend/app/risks/`)
| File | Holds |
|---|---|
| `context.py` | `PrintSetup` (input numbers with defaults) and `CheckContext` (placed mesh, setup, cached helpers) |
| `engine.py` | `CHECKS` list, `analyze(stored_mesh, rotation, setup, units_guess, repair_report) -> RiskReport` |
| `regions.py` | grouping faces into connected regions, area, outline span |
| `basic.py` | `build_volume`, `units`, `mesh_errors` |
| `bodies.py` | `separate_pieces`, `sealed_cavity` |
| `overhang.py` | `overhang`, `bridge` |
| `thickness.py` | `thin_wall` |
| `stability.py` | `bed_adhesion`, `tipping`, `warping` |

New schema types in `schemas.py`: `Severity`, `RiskType`, `Risk`, `RiskReport`.

## Data flow
```
stored mesh + rotation ──placed()──> placed mesh (same face order)
                                        │
                     CheckContext(placed, setup, units, repair)
                                        │
                 for check in CHECKS: check(ctx) -> list[Risk]   (each in try/except, time budget)
                                        │
                        sort by severity, stable ids, summary ──> RiskReport
```
`placed()` keeps face order, so a face index in the placed mesh is the same face in the stored mesh. The viewer
highlights faces of the stored mesh.

## PrintSetup (until spec 03 supplies profiles)
| Field | Default | Used by |
|---|---|---|
| `bed_mm` | (256, 256, 256) | build_volume |
| `nozzle_mm` | 0.4 | thin_wall |
| `layer_mm` | 0.2 | overhang, bridge, bed contact |
| `overhang_limit_deg` | 45 | overhang |
| `bridge_limit_mm` | 10 | bridge |
| `warp_tendency` | `low` | warping |

## Decisions
- **Cached helpers on `CheckContext`:** face normals, areas, centroids, the face adjacency graph, bodies and the
  footprint are computed once and shared, so checks stay cheap.
- **Regions** are connected components of the face adjacency graph restricted to the selected faces
  (`scipy.sparse.csgraph.connected_components`). The span uses Shapely's `minimum_rotated_rectangle` on the
  union of the region's triangles projected to xy.
- **Thin walls:** sample up to 20,000 faces weighted by area. Cast from each centroid, offset 1e-4 mm inward,
  along the inward normal (trimesh's ray engine). Ignore hits whose surface faces the same way (grazing). Group
  the thin faces into regions, one risk per region, thinnest value reported.
- **Bodies:** `mesh.split(only_watertight=False)`. A body is inside another WHEN all its vertices are inside that
  body's watertight mesh (`contains` on a sample of 64 vertices).
- **Footprint:** union of xy projections of down-facing faces within half a layer of z = 0. Centre of mass from
  the watertight mesh, or the area centroid when not watertight.
- **Stable ids:** `"{type}-{n}"`, numbered in check order after sorting regions by their lowest face index.
- **Time budget:** each check starts only if time is left. A check over budget is not interrupted (Python cannot
  do that safely), but no later check starts. Cheap checks (`build_volume`, `units`, `mesh_errors`) always run.
- **Face cap:** 50,000 indices per risk, `metrics.total_faces` keeps the real count.

## Testing
- New sample models in `samples/`, made by `samples/make_samples.py` (written fresh): calibration cube, overhang
  tee, thin-wall box, tall pin, large flat plate, sealed cavity, bridge, inch-scale part, too-big part, sphere.
  Each sample has one expected risk type and the test checks it is found.
- Example tests for each acceptance criterion with hand-built meshes.
- Property tests: a box never has overhang, bridge or thin-wall risks in any of its 6 face-down orientations;
  turning a part about Z keeps the set of risk types (Requirement 13); ids are stable across two runs; risks are
  always sorted by severity.
- A crashing check is simulated by registering a check that raises; the report still has the other risks and
  names it under `not_checked`.
