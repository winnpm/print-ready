# Requirements: Risk engine

## Introduction
The risk engine looks at a part as it will sit on the print bed and lists what could go wrong, in plain
language, with the faces to highlight in the viewer. It needs the placed mesh (spec 01) and a few numbers
about the printer and material. Full printer and material profiles come in spec 03, so this spec takes
those numbers as an input with sensible defaults.

## Glossary
- **Placed mesh:** the stored mesh rotated and dropped onto the bed (spec 01, Requirement 5).
- **Print setup:** the numbers a check needs: bed size, nozzle diameter, layer height, the material's
  overhang limit, bridge limit and warp tendency.
- **Severity:** `critical` (the print will fail or cannot start), `warning` (likely to fail or look bad),
  `info` (worth knowing, no action needed).

## Requirements

### Requirement 1: One report from many checks
**User story:** As a user, I want one list of everything that could go wrong, worst first, so that I know what
to fix before I print.

#### Acceptance criteria
1. The engine SHALL run every registered check on the placed mesh and return one report.
2. Each risk SHALL have an id, type, severity, title, a plain-language explanation of why it fails, a suggestion
   of what to do, the indices of the faces involved (in the stored mesh), a location in mm, and the measured
   numbers it is based on.
3. The report SHALL list risks critical first, then warning, then info. Within a severity, checks keep their
   registered order.
4. The report SHALL carry a one-line summary and the settings hash it was computed for.
5. WHEN a check raises an error or the time budget (default 60 s) runs out THEN the other checks SHALL still
   report, and the report SHALL name each check that could not run.
6. Risk ids SHALL be stable: the same mesh and setup SHALL give the same ids.
7. WHEN a risk covers more than 50,000 faces THEN the face list SHALL be capped and the risk SHALL say how many
   faces it covers in total.

### Requirement 2: Fits the printer
1. WHEN the placed part is larger than the bed in x, y or z THEN the engine SHALL report a critical
   `build_volume` risk naming the axis and both sizes.

### Requirement 3: Units look wrong
1. WHEN the unit guess (spec 01) is not millimetres, or is millimetres with low confidence, THEN the engine SHALL
   report a `units` warning with the guess's reason and the size it would have after scaling.

### Requirement 4: Mesh problems
1. WHEN the mesh is not watertight after repair THEN the engine SHALL report a `mesh_errors` warning that the
   slicer may fill or skip parts of it, and that the volume is approximate.

### Requirement 5: Separate pieces
1. WHEN the part has more than one body THEN the engine SHALL report a `separate_pieces` info risk with the count.
2. WHEN a body does not touch the bed and is not inside another body THEN that risk SHALL be a warning: the piece
   will print in mid-air.

### Requirement 6: Sealed cavities
1. WHEN a body lies wholly inside another body THEN the engine SHALL report a `sealed_cavity` warning: the cavity
   prints hollow, any support inside it can never be removed, and the user may want to add a drain hole or
   make it solid.

### Requirement 7: Overhangs
**User story:** As a user, I want to see which surfaces hang out too far without support.

1. A face is overhanging WHEN its normal points down at more than the material's overhang limit from vertical
   (default 45°), and its centre is more than one layer above the bed. (Using the centre, not the lowest
   corner, so a large sloped face that starts at the bed is still checked.)
2. Faces within 10° of facing straight down are bridges or flat ceilings (Requirement 8), not overhangs.
3. Overhanging faces SHALL be grouped into connected regions. Regions smaller than 4 mm² SHALL be ignored.
4. Each region SHALL be one risk: warning, or critical WHEN its area is over 400 mm².
5. The suggestion SHALL name supports and, where it helps, a different orientation.

### Requirement 8: Bridges and flat ceilings
1. Faces within 10° of facing down, with their centre more than one layer above the bed, SHALL be grouped into
   connected regions.
2. A region is held up along the edges where it meets a face lying below it (a wall going down towards the bed).
   Its span is twice the largest distance, seen from above, from any point of the region to such an edge.
   (Changed during implementation: the first draft used the shorter side of the region's bounding rectangle,
   which called a 10 mm wide cantilever arm of any length a short bridge.)
5. WHEN a region is not held up along any edge THEN it SHALL be a warning `bridge` risk: it would be printed in mid-air.
3. WHEN the span is at most the material's bridge limit (default 10 mm) THEN the region SHALL be an info
   `bridge` risk: it should print with good cooling.
4. WHEN the span is greater THEN it SHALL be a warning `bridge` risk: the middle will sag without support.

### Requirement 8a: When supports are on (added after the first live assistant run)
The first version reported "Overhang needs support" even with supports switched on and 1.15 g of support sliced,
so a correctly set-up part still showed warnings.
1. WHEN supports are `everywhere`, an overhang, a long bridge or a flat underside with nothing below SHALL be an info
   risk "… held up by supports", noting that the surface comes out rougher.
2. WHEN supports are `from bed only` AND more than half of the region (sampled, up to 200 points) has another part of
   the model straight below it THEN it SHALL stay a warning "Bed supports can't reach this …", suggesting supports
   everywhere or another orientation. Otherwise it SHALL be the info risk of 8a.1.
3. These risks SHALL carry `held_by_supports: true`, and the recommender SHALL still count them as needing supports,
   so recommending again does not switch supports off.

### Requirement 9: Thin walls
1. The engine SHALL measure wall thickness by casting a ray inward from sampled faces to the opposite surface.
2. WHEN a region is thinner than the nozzle diameter THEN it SHALL be a critical `thin_wall` risk: the slicer
   will leave it out.
3. WHEN it is thinner than two line widths (default 2 × nozzle) THEN it SHALL be a warning: it prints weak.
4. No more than 20,000 rays SHALL be cast, so large meshes stay fast. The risk SHALL report the thinnest value found.

### Requirement 10: Bed contact
1. The footprint is the area of faces that face down and lie within half a layer of the bed.
2. WHEN the footprint is zero THEN it SHALL be a critical `bed_adhesion` risk: the part touches the bed only at a
   point or edge.
3. WHEN the footprint is under 5% of the part's largest cross-section seen from above, or under 25 mm², THEN it
   SHALL be a warning suggesting a brim or a different orientation.

### Requirement 11: Tipping and slender parts
1. WHEN the centre of mass, seen from above, falls outside the footprint THEN it SHALL be a critical `tipping` risk.
2. WHEN the height is more than 6 times the footprint's narrowest width THEN it SHALL be a warning `tipping` risk:
   the part may wobble or snap off as it gets taller.

### Requirement 12: Warping
1. WHEN the footprint's longest side exceeds a limit that depends on the material's warp tendency
   (low 180 mm, medium 120 mm, high 60 mm) THEN it SHALL be a `warping` warning: the corners may lift.
2. WHEN it exceeds half that limit THEN it SHALL be info.

### Requirement 13: Placement does not change the verdict on symmetric parts
1. Turning a part about the vertical axis SHALL NOT change which risk types are reported, apart from
   `build_volume` (a long part can fit straight but not at an angle, even on a square bed).
