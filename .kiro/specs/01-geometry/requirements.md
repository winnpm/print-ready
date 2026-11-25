# Requirements: Geometry (load, repair, measure, place)

## Introduction
Everything PrintReady says about a part starts from its geometry. This spec covers reading a model file,
repairing it, measuring it, guessing its units, and computing where it sits on the print bed. It has no
UI and no slicer. Later specs (risks, planning, viewer) build on it.

## Requirements

### Requirement 1: Read common model files
**User story:** As a hobbyist, I want to drop in whatever file my CAD tool exported, so that I do not have
to convert it first.

#### Acceptance criteria
1. WHEN a file has the extension .stl, .3mf or .obj THEN the system SHALL load it as a triangle mesh.
2. WHEN a file has the extension .step or .stp THEN the system SHALL tessellate it into a triangle mesh.
3. WHEN the extension is not supported THEN the system SHALL refuse the file and list the supported formats.
4. WHEN the file contents do not match its extension, or are empty or corrupt THEN the system SHALL refuse it with a message that says what is wrong.
5. WHEN a file is larger than the configured limit (default 100 MB) THEN the system SHALL refuse it before parsing.
6. WHEN a 3MF or OBJ file contains several objects THEN the system SHALL combine them into one mesh.

### Requirement 2: Repair the mesh
**User story:** As a user, I want small flaws fixed automatically, so that the checks are not thrown off by them.

#### Acceptance criteria
1. The system SHALL merge duplicate vertices and remove degenerate and duplicate faces.
2. The system SHALL make face winding consistent and the normals point outward.
3. The system SHALL fill small holes.
4. The system SHALL return a repair report listing what it changed and whether the mesh is watertight afterwards.
5. WHEN the mesh cannot be made watertight THEN the report SHALL say so, and the volume SHALL be marked as approximate.
6. Repairing an already repaired mesh SHALL change nothing.

### Requirement 3: Measure the part
#### Acceptance criteria
1. The system SHALL report size (x, y, z in mm), volume (mm³), surface area (mm²), triangle count and the number of separate bodies.
2. The measurements SHALL be unchanged by rotating the mesh, apart from the size axes.

### Requirement 4: Guess the units
**User story:** As a user, I want to be warned when my part looks like it was designed in inches or metres.

#### Acceptance criteria
1. The system SHALL return a unit guess (mm, inch, m or unknown), the scale factor to mm, a confidence (high, medium, low) and a plain-language reason.
2. WHEN the largest dimension is between 5 mm and 400 mm THEN the guess SHALL be mm with high confidence.
3. WHEN the largest dimension is under 0.5 THEN the guess SHALL be metres. WHEN it is between 0.5 and 5 THEN the guess SHALL be inches with medium confidence, and the reason SHALL say that tiny parts in mm are also possible.
4. A STEP file SHALL be taken as mm.
5. The system SHALL NOT rescale a model by itself. Scaling happens only when the user asks.

### Requirement 5: Place the part on the bed
#### Acceptance criteria
1. Given a 3x3 rotation, the system SHALL return the rotated mesh dropped so its lowest point is at z = 0 and centred on x and y.
2. The rotation SHALL be a proper rotation (determinant 1). The system SHALL refuse anything else.
3. Placing a mesh SHALL NOT change its volume or surface area.
4. The stored mesh SHALL keep its original frame. Placement produces a new mesh.

### Requirement 6: Scale on request
#### Acceptance criteria
1. WHEN the user supplies a factor greater than 0 THEN the system SHALL return the mesh scaled uniformly by it.
2. Scaling by k SHALL multiply the volume by k³ and the surface area by k².
