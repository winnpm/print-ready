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
  (`scipy.sparse.csgraph.connected_components`).
- **Bridge span:** for every region, the boundary edges whose outside face has its centre below the edge are
  "held up" edges. Points are spread over the region on a barycentric grid (about 5,000 per region; corners and
  centroids alone missed the middle of large triangles and under-measured a 30 mm gap as 20 mm). The span is
  twice the largest point-to-held-edge distance (Shapely, vectorised).
- **Thin walls:** sample up to 20,000 faces weighted by area. From each centroid, offset 1e-4 mm inward, cast a
  short segment along the inward normal, only 1.5 × two line widths long (anything thicker is fine). Candidate
  triangles come from the mesh's R-tree, then a vectorised Moller-Trumbore test gives the distance. Only hits on
  a surface facing the same way as the ray count (the ray is leaving the solid). trimesh's general ray caster
  was dropped: it ran out of memory (4 GB) on a 1.3M-triangle part. rtree's bulk `intersection_v` returns None
  once a query has several hits (rtree 1.4.0), so boxes are queried one at a time.
- **Thin-wall regions:** one risk per region of at least 1 mm². With more than 10 regions in one severity they are
  reported as one risk "in many places". When the mesh was sampled, the area filter is skipped.
- **Bodies:** `mesh.split(only_watertight=False)`. A body is inside another WHEN all its vertices are inside that
  body's watertight mesh (`contains` on a sample of 64 vertices).
- **Footprint:** union of xy projections of down-facing faces within half a layer of z = 0. Centre of mass from
  the watertight mesh, or the area centroid when not watertight.
- **Stable ids:** `"{type}-{n}"`, numbered in check order after sorting regions by their lowest face index.
- **Time budget:** each check starts only if time is left. A check over budget is not interrupted (Python cannot
  do that safely), but no later check starts. Cheap checks (`build_volume`, `units`, `mesh_errors`) always run.
- **Face cap:** 50,000 indices per risk, `metrics.total_faces` keeps the real count.

## Measured performance (Docker, 4 GB)
| Part | Triangles | Time | Peak memory |
|---|---|---|---|
| Sphere | 327,680 | 1.8 s | 374 MB |
| Subdivided plate | 786,432 | 4.4 s | 705 MB |
| Sphere | 1,310,720 | 6.6 s | 1.1 GB |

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
