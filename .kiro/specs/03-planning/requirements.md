# Requirements: Profiles, orientation, settings and slicing

## Introduction
Spec 02 says what could go wrong. This spec says how to print the part: on which printer and material,
which way up, with which settings, and how long it takes and how much plastic it uses. It replaces the
placeholder `PrintSetup` of spec 02 with real printer and material profiles. It has no UI; the API and viewer
come in spec 04.

## Glossary
- **Profile:** a printer or a material, with the numbers the checks, the recommender and the slicer need.
- **Built-in profile:** shipped in `backend/app/profiles/`. **Custom profile:** added by the user; it is
  labelled "custom" everywhere it appears.
- **Print settings:** the user's choices for one part: printer, material, nozzle, layer height, infill, walls,
  top and bottom layers, supports, bed adhesion, and the rotation (spec 01).
- **Estimate:** print time, filament length and weight, the waste split, and the material cost.

## Requirements

### Requirement 1: Printer profiles
1. The system SHALL ship profiles for common desktop printers: Bambu Lab X1 Carbon, P1S, A1 and H2D; Prusa MK4S,
   CORE One and MINI+; Creality Ender-3 V3, K1 and K1C; Elegoo Neptune 4 Pro; Anycubic Kobra 3; and a
   "Generic 220 mm" printer.
2. Each printer SHALL have a name, the build volume (x, y, z in mm), the nozzle sizes it can use, a default
   nozzle, the bed's maximum temperature, whether it is enclosed, whether its stock nozzle is hardened (for
   abrasive filaments), and the motion values the slicer needs for a realistic time (typical print speed,
   maximum speed and acceleration). Numbers come from the makers' published specifications.
3. The user SHALL be able to add a custom printer by giving at least a name and a build volume. Missing values
   SHALL take the Generic printer's values, and the system SHALL say which ones it filled in.

### Requirement 2: Material profiles
1. The system SHALL ship profiles for PLA, PLA+, PLA-CF, PETG, PETG-CF, ABS, ASA, TPU 95A and Nylon (PA).
2. Each material SHALL have a name, filament type, density, nozzle and bed temperatures, cooling fan level,
   maximum flow rate, overhang limit, bridge limit, warp tendency, the temperature it softens at, whether it is
   flexible, whether it suits outdoor use, whether it needs an enclosure, whether it is abrasive, how easy it is to
   print (1 to 5), how strong it is (1 to 5), and a price per kg. Values are typical figures for the material,
   not one brand.
3. Prices SHALL be editable by the user and SHALL be shown in the user's chosen currency label (default "USD").
   The system SHALL NOT convert currencies.
4. The user SHALL be able to add a custom material. Missing values SHALL come from the closest built-in material
   of the same filament type, or PLA, and the system SHALL say which ones it filled in.
5. WHEN a material needs a hotter bed or an enclosure than the chosen printer has, or is abrasive and the printer's
   nozzle is not hardened, THEN the system SHALL warn.

### Requirement 3: Print settings
1. The settings SHALL be validated: layer height from 25% to 75% of the nozzle, infill 0 to 100%, walls 1 to 10,
   top and bottom layers 0 to 20, a known infill pattern, supports `off`, `from bed only` or `everywhere`, and
   adhesion `none`, `skirt`, `brim` or `raft`.
2. A settings hash SHALL be computed from the settings and the model's identity. Any change to either SHALL change
   the hash, and the same inputs SHALL always give the same hash.
3. The system SHALL turn the chosen profiles and settings into the numbers the risk engine needs (bed size, nozzle,
   layer height, overhang and bridge limits, warp tendency).

### Requirement 4: Choose an orientation
**User story:** As a beginner, I want the app to suggest which way up to print, and tell me why.

1. The system SHALL consider at least: each of the 6 axis-aligned directions down, and the largest flat faces of
   the part's convex hull facing down.
2. Each candidate SHALL be scored on: area needing support, contact with the bed, height (a proxy for time),
   and whether it fits the printer. A candidate that does not fit SHALL rank below every candidate that fits.
3. The system SHALL return up to 5 candidates, best first, each with its rotation, its numbers, and one plain
   sentence saying why it is good or what it costs.
4. The search SHALL finish in under 5 s on a 1M-triangle part.
5. The user's current orientation SHALL be marked when it matches a candidate.

### Requirement 5: Recommend settings, with a reason for each
**User story:** As someone who has never opened a slicer, I want sensible settings and to understand why each
one was chosen.

1. The user MAY say what the part is for: `decorative`, `everyday` or `load-bearing`; where it will be used:
   `indoors`, `outdoors` or `hot place`; and what matters most: `speed`, `strength`, `looks`, `save material`.
2. From that, the part's risks and its geometry, the system SHALL recommend every print setting.
3. Every recommended value SHALL come with a one-sentence reason that names the fact it is based on (for example
   "Supports from the bed only: 2 overhangs need support and none start above another part of the model").
4. WHEN the user has picked a material THEN the recommender SHALL keep it, and say if it is a poor fit.
5. The system SHALL rank all materials for the part's use, each with a verdict (`good`, `ok`, `poor`) and the main
   reason.
6. Recommendations SHALL be rules in one table that a test can read, not scattered through code.

### Requirement 6: Slice and estimate
**User story:** As a user, I want real print time and plastic numbers, not a guess.

1. The system SHALL slice the placed part with PrusaSlicer (headless) using the chosen profiles and settings.
2. The estimate SHALL include print time, filament length and weight, the weight that goes into the part,
   into supports and into the skirt, brim or raft, and the material cost.
3. WHEN slicing fails, times out (default 300 s), or PrusaSlicer is missing THEN the system SHALL return a rough
   estimate from the volume and settings, clearly labelled as rough, with the reason the slicer was not used.
4. Every estimate SHALL say where it came from (`slicer` or `rough`) and carry the settings hash.
5. WHEN the part has more than 300,000 triangles THEN the slicer SHALL get a simplified copy, and the estimate
   SHALL say so.
6. The produced G-code SHALL be kept so later specs can offer it for download.
7. Every slicer estimate SHALL carry this note, shown wherever the time is shown: "Time and filament are PrusaSlicer's
   estimate with typical speeds for this printer. The slicer you print with, its settings, and your printer's
   firmware can give different numbers, so treat this as a guide."

### Requirement 7: Layer-by-layer print preview
**User story:** As a user, I want to see how the printer will build the part, layer by layer, so that I can spot
gaps, supports and first-layer problems before I print.

1. From the produced G-code the system SHALL build a toolpath: for every layer its height, and the extrusion moves
   in it, each tagged with its kind: outer wall, inner wall, overhang wall, infill, solid infill, top surface,
   bridge, gap fill, skirt or brim, support, support interface, or other.
2. For each kind the system SHALL report the filament weight. For each layer and each kind it SHALL report an
   approximate time from move lengths and feed rates, labelled as approximate.
3. The toolpath SHALL be sent to the browser in a compact binary form (32-bit floats), not JSON per move.
4. WHEN the toolpath has more than 3 million moves THEN infill moves SHALL be thinned until it fits, and the
   toolpath SHALL say it was thinned.
5. The toolpath SHALL carry the settings hash of the slice it came from.
6. Reading the G-code of a 20 mm cube SHALL take under 1 s, and of a 2-hour print under 10 s.
