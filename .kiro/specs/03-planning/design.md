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
3. Scoring uses vectorised face maths only, not the full risk engine:
   `support_area` = area of faces leaning past the material's overhang limit and above the bed;
   `contact` = area of faces within half a layer of the bed facing down; `height` = z extent.
   Score = support_area × 1.0 + height × 2.0 − min(contact, 400) × 0.5, plus a large penalty if it does not fit.
4. The top 5 are re-checked with the full risk engine, and the counts of critical and warning risks are attached.
5. For speed on big meshes, face normals and areas are computed once; each candidate only rotates normals
   (3×N matrix product) and vertex z values.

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
- Rough estimate: volume × (infill share + wall share) × density for weight; time from weight ÷ the material's flow
  rate × 1.6 for travel and slow moves. Labelled `rough` with the reason.
- Simplification over 300,000 triangles with `fast_simplification` to 300,000.

## Testing
- Profiles: every built-in file validates; ids are unique; custom profiles fill and report defaults.
- Settings: validation bounds; hash changes on any field and on the model key, and is stable (property test).
- Orientation: the tall pin is laid down; the wedge is turned so its overhangs face up or sit on the bed; every
  candidate rotation is a proper rotation and its placed part fits when it says it fits (property test); 1M
  triangles under 5 s.
- Recommender: each rule fires in a test case; every recommended setting has a reason; a chosen material is kept;
  a hot-place load-bearing part never ranks PLA `good`.
- Slicer: the calibration cube slices; time and weight are in a plausible range (20 mm cube at 15% infill: 5 to
  15 g, 10 to 60 min); supports add support weight on the wedge with supports on and none with them off; a brim
  adds skirt/brim weight; a forced failure (bad binary path) gives a `rough` estimate with a reason; a timeout
  gives `rough` too.
