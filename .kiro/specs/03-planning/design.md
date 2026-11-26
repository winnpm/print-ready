# Design: Profiles, orientation, settings and slicing

## Modules
| File | Holds |
|---|---|
| `profiles/printers.json`, `profiles/materials.json` | built-in profiles (data, not code) |
| `profiles/__init__.py` | `PrinterProfile`, `MaterialProfile` loaders, `printer(id)`, `material(id)`, `make_custom_*`, `compatibility_warnings` |
| `planning/settings.py` | `PrintSettings` validation helpers, `settings_hash`, `print_setup(printer, material, settings)` |
| `planning/orient.py` | `find_orientations(mesh, printer, material) -> list[OrientationCandidate]` |
| `planning/rules.py` | the recommendation rule table |
| `planning/recommend.py` | `recommend(stats, report, context, printer, materials, chosen) -> Recommendation`, `rank_materials` |
| `planning/slicer.py` | `slice_part(mesh, printer, material, settings, out_dir) -> Estimate`, config writer, G-code reader, rough estimate |

Schema additions (`schemas.py`): `PrinterProfile`, `MaterialProfile`, `PrintSettings`, `SupportMode`, `Adhesion`,
`PartContext`, `OrientationCandidate`, `SettingReason`, `Recommendation`, `MaterialFit`, `Estimate`.

## Profiles
JSON files keep data out of code, so adding a printer is one entry. Each entry is validated by its Pydantic model
at start-up; a bad file fails the tests. Motion limits are the makers' published maximums, used only so
PrusaSlicer's time estimate is in the right range. The estimate is labelled "as sliced by PrusaSlicer"; firmware
on the real printer may differ.

Custom profiles get `custom: true` and the list of fields that were filled from a default (`filled_in`).

## Settings hash
SHA-256 of canonical JSON (`sort_keys`, fixed float rounding to 6 places) of the settings plus a model key
(the stored mesh's content hash, given by the caller). First 16 hex characters.

## Orientation search
1. Candidate "down" directions: the 6 axes, plus the normals of the convex hull's facets grouped by direction
   (within 3°), the 20 largest by area. Duplicates (within 3°) are merged.
2. Each direction gives the rotation that turns it to -Z (Rodrigues; a 180° turn about x when it is already +Z).
   When the part fits only after a quarter turn about z, the quarter turn is added.
3. Scoring uses vectorised face maths only, not the full risk engine:
   `support_area` = area of faces leaning past the material's overhang limit and above the bed;
   `contact` = area of faces within half a layer of the bed facing down; `height` = z extent.
   Score = support_area × 1.0 + height × 2.0 − min(contact, 400) × 0.5, plus a large penalty if it does not fit.
4. The top 5 are re-checked with the risk checks that depend on orientation (build volume, bed contact, tipping,
   overhangs, bridges, warping), and the counts of critical and warning risks are attached. Thin walls, pieces and
   cavities do not change with orientation, so they are not re-run.
5. For speed on big meshes, the search works on a simplified copy (100,000 triangles, `geometry/simplify.py`), and
   the hull is built from a sample of 20,000 vertices (it only proposes directions; each is scored on the copy).
   Each candidate only rotates normals, centroids and vertex z values (N×3 matrix products). The first version used
   300,000 triangles and the full hull and took 5.5 s on 1.3M triangles; this one takes 2.5 s.
6. `rotation_to_down` uses the axis-angle form with `atan2`. The first version used `(1 - c) / s²`, and a property
   test found it lost accuracy for directions within 1e-6 of straight up.

## Recommendation rules
`rules.py` holds a list of `Rule(setting, when, value, reason)` entries checked in order; the first match wins for
each setting. `when` is a small predicate over a `Facts` object (use, environment, priorities, risk counts by type,
part height, volume, thinnest wall, chosen material). Reasons are templates filled from `Facts`, so every reason
names a fact. Examples:

| Setting | When | Value | Reason |
|---|---|---|---|
| layer height | priority looks | 0.12 mm | finer layers hide the steps on curved surfaces |
| layer height | priority speed | 0.28 mm | thicker layers finish about a third sooner |
| infill | load-bearing | 40% gyroid | strong in every direction for parts that carry weight |
| infill | decorative | 10% | the part only has to hold its shape |
| walls | load-bearing or thin wall risk | 4 | most of a part's strength comes from its walls |
| supports | overhang risks above bed | from bed only | N overhangs need support |
| adhesion | warping or small contact | brim | it holds the edges down |

Material ranking scores each material on: heat (environment vs softening point), outdoor use, flexibility needs,
strength for load-bearing, ease (priority), warp tendency vs part size, and the printer's bed temperature and
enclosure. Verdict: `good` ≥ 70, `ok` ≥ 40, else `poor`; the lowest-scoring factor is the reason.

## Slicer
- Config is written as an INI with PrusaSlicer option names (`bed_shape`, `max_print_height`, `nozzle_diameter`,
  `layer_height`, `first_layer_height`, `fill_density`, `fill_pattern`, `perimeters`, `top_solid_layers`,
  `bottom_solid_layers`, `support_material`, `support_material_buildplate_only`, `support_material_threshold`,
  `brim_width`, `skirts`, `raft_layers`, `filament_diameter`, `filament_density`, `temperature`,
  `bed_temperature`, `filament_type`, `filament_cost`, `filament_max_volumetric_speed`, `machine_max_*`,
  `gcode_flavor = marlin2`, `use_relative_e_distances = 1`).
- The placed mesh is written as binary STL; the command is
  `prusa-slicer --export-gcode --load cfg.ini --center X,Y --output part.gcode part.stl`, run with a timeout, in a
  temporary folder, with `--datadir` pointing at an empty folder so no user config leaks in.
- G-code reading: totals from PrusaSlicer's footer comments (`estimated printing time (normal mode)`,
  `filament used [mm]`, `filament used [g]`). The waste split sums relative E moves per `;TYPE:` section
  (`Support material`, `Support material interface`, `Skirt/Brim`, and raft layers), converted to grams with the
  filament diameter and density.
- Rough estimate: shell = min(volume, area × walls × line width); plastic = shell + (volume − shell) × infill;
  weight = plastic × density; time = plastic ÷ the lower of the material's flow limit and the printer's typical
  speed × line width × layer height, × 1.5 for travel and slow moves. Labelled `rough` with the reason.
- Simplification over 300,000 triangles with `fast_simplification` to 300,000.
- Speeds: perimeters at 0.8 × the printer's typical speed, outer wall 0.5 ×, infill 1.0 ×, top surfaces 0.5 ×,
  travel 2 × (capped at the printer's maximum). The material's maximum flow then caps them, as in any slicer.
- Support threshold: PrusaSlicer measures slope from horizontal, so `support_material_threshold = 90 − overhang limit`.
- `arc_fitting = disabled`, so every move is a straight line the preview can draw.

## Toolpath (`planning/toolpath.py`)
- One pass over the G-code lines. State: position, feed rate, current layer (`;LAYER_CHANGE` then `;Z:`), current
  kind (`;TYPE:`). A `G1` with X or Y and a positive E is an extrusion segment.
- Kinds map from PrusaSlicer's `;TYPE:` names to the 12 kinds in Requirement 7.1.
- Arrays: segments `float32 (N, 4)` (x0, y0, x1, y1), kind `uint8 (N,)`, layer z `float32 (L,)`, layer start
  `uint32 (L,)`. Time per segment = length ÷ feed rate, summed per layer and kind.
- Binary form: 4-byte header length, a JSON header (kinds, layer z, layer starts, per-kind grams and times, thinned
  flag, settings hash), then the segment and kind arrays, each 4-byte aligned.
- Thinning keeps every k-th infill segment, with the smallest k that fits 3 million.
- Raft layers come out of PrusaSlicer as support; the support in the first `raft_layers` layers counts as adhesion.

## Testing
- Profiles: every built-in file validates; ids are unique; custom profiles fill and report defaults.
- Settings: validation bounds; hash changes on any field and on the model key, and is stable (property test).
- Orientation: the tall pin is laid down; the wedge is turned so its overhangs face up or sit on the bed; every
  candidate rotation is a proper rotation and its placed part fits when it says it fits (property test); 1M
  triangles under 5 s.
- Recommender: each rule fires in a test case; every recommended setting has a reason; a chosen material is kept;
  a hot-place load-bearing part never ranks PLA `good`.
- Slicer: the calibration cube slices; time and weight are in a plausible range (20 mm cube at 15% infill: 2.5 to
  6 g, 10 to 60 min; worked out by hand as about 2,900 mm³ of plastic, 3.6 g. The first draft's 5 to 15 g was
  wrong, and PrusaSlicer's 3.51 g agrees with the hand figure); supports add support weight on the wedge with supports on and none with them off; a brim
  adds skirt/brim weight; a forced failure (bad binary path) gives a `rough` estimate with a reason; a timeout
  gives `rough` too; every slicer estimate carries the note from Requirement 6.7.
- Toolpath: the cube's toolpath has one layer per layer height (first layer aside), its top z equals the cube's
  height, its per-kind grams add up to the slicer's total within 2%; the binary form round-trips; thinning keeps
  every non-infill move; timing targets from Requirement 7.6.

## Implementation notes
- PrusaSlicer 2.9.2 refuses relative extrusion without `layer_gcode = G92 E0`; the config sets it.
- Filament moves with no travel (retract, then the push back) cancel out and are not counted. Counting the push
  back alone made the per-kind total 30% higher than PrusaSlicer's own.
- Raft layers are tagged `Support material` and `Support material interface` by PrusaSlicer; both count as adhesion
  in the first `raft_layers` layers.
- A material that is a little fussier than PLA (ease 4) now loses 6 points, so with no other context PLA ranks above
  PETG instead of tying and winning on the alphabet.

## Measured performance (Docker, 4 GB)
| Task | Size | Time | Peak memory |
|---|---|---|---|
| Orientation search | 1,310,720 triangles | 2.5 s | 773 MB |
| Orientation search | 196,608 triangles | 0.9 s | |
| Slice + read toolpath | 60 mm cylinder, 1.9 h print, 17 MB G-code, 586,577 moves | 2.0 s + 0.7 s | |
| Slice + read toolpath | 80 mm cylinder, 4.2 h print, 38 MB G-code, 1,324,233 moves | 3.5 s + 1.5 s | 1.5 GB |
| Binary toolpath | 1,324,233 moves | 22.5 MB | |
