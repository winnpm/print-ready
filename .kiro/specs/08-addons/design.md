# Design: Add-ons

## A. Undo
- `Job.undo: list[UndoEntry]` (newest last, at most 20). `UndoEntry(label, state, meshes)` where `state` is
  `job.model_dump(include=UNDO_FIELDS)` and `meshes` maps part id to a backup folder name (only for changes that
  replace a mesh). `UNDO_FIELDS = {settings, context, settings_reviewed, material_chosen, parts}`.
- `services._remember(job, label, meshes=())` is called by each changing service just before it saves. Mesh
  backups copy `mesh.stl` to `undo/<n>/<part>.stl`; trimming the stack deletes the old folders.
- `services.undo(ws, id, version)`: pop, restore the fields, copy back any meshes (then re-measure and rebuild the
  viewer copy), re-check risks, save. Results stay keyed by settings hash, so a result for the restored settings
  becomes current again.
- Recommend counts as one change, though it sets many fields.

## B. Material saver
- `planning/saver.py`: `saver_settings(current, context, report, printer, material)` applies these in order, each
  skipped when it would break a rule for the part's use:
  infill: 15% -> 8% (decorative 5%), never below 10% when load-bearing; pattern -> lightning unless load-bearing;
  walls: 3+ -> 2 unless load-bearing or outdoors; top layers 5+ -> 4; adhesion: brim/raft -> skirt unless the risks
  call for them; supports: everywhere -> from bed only when bed supports reach every supported area.
- Each candidate change is checked with the risk engine; a change that adds a critical or warning risk is dropped.
- `services.material_saver(ws, id)`: slices the current and the saver settings (the current slice is reused when
  fresh), returns both estimates and the difference. Results are cached on the job keyed by the settings hash.
  `apply_material_saver` saves the saver settings (undoable). Slicing counts against the slice limit.

## C. Cut tool
- `geometry/cut.py`: `cut(mesh, rotation, axis, position_mm) -> (lower, upper)`. The plane is defined in print
  position (axis x, y or z, at a coordinate of the placed part), turned into the model frame with the placement
  transform, then `manifold3d.Manifold.split_by_plane` cuts it; both halves are closed by the cut.
- Keep one side: replace the part's mesh (backup for undo). Keep both: the selected side replaces the part and the
  other becomes a new part on the plate (needs D; until D lands, only "keep one side" is offered).
- Each piece is turned so its cut face lies on the bed when that face is the lower one; otherwise it keeps the
  part's rotation.

## D. Several parts on one plate
- `Part(part_id, name, filename, source_format, stats, units, repair, model_key, view_simplified, rotation, copies,
  positions)`. Part `p0` is the first model and lives at the job's root folder (old jobs load unchanged); others in
  `parts/<id>/`. Part ids are never reused (`next_part`), so undo stays correct. The job's top-level model fields
  and `settings.rotation` mirror the selected part (`Job.sync` / `Job.pull`), so the single-part code (risk checks,
  orientations, cut, scaling) acts on the selected part unchanged. The settings hash leaves the rotation out and
  covers every part's mesh, rotation and copy positions, so selecting a part changes no result.
- Per-part risk reports are cached on disk by their setup hash (`risk-cache/`), so moving a copy re-checks only the
  plate. The plate is arranged again after any change to a footprint, the copies, or the printer.
- Moving without dragging: in Move parts mode, buttons nudge a copy of the selected part by 5 mm (WCAG 2.5.7).
- Positions are offsets of each copy's centre from the bed centre, in mm. `arrange(parts, bed)`: shelf packing by
  each copy's footprint rectangle with a 5 mm gap, largest first; copies placed by hand keep their spot.
- Plate checks (new risk types `plate_overlap`, `plate_outside`): footprints overlapping (critical, both parts named),
  a copy outside the bed (critical). Per-part risks get ids prefixed with the part id (except p0) and `part_id`.
- Slicing: each copy placed and moved to its position is written as its own STL; PrusaSlicer is given all of them
  with `--merge --dont-arrange`, in bed coordinates. Per-part plastic and time are taken from the toolpath by
  assigning each move to the copy whose footprint contains it.
- Viewer: one mesh per copy, each with its rotation and offset. "Move parts" mode: drag a copy on the bed plane;
  on release, PATCH its position and re-check the plate. The selected part is outlined and is the one the
  Orientation card and the cut tool act on.

## Testing
Each section: example tests for every acceptance criterion, plus property tests where a rule always holds
(undo after any sequence of changes restores the start; a cut's two halves add up to the original volume;
arranged copies never overlap and stay on the bed).
