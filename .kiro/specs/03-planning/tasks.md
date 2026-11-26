# Tasks: Profiles, orientation, settings, slicing and print preview

- [x] 1. Schema types for profiles, settings, context, orientation, recommendation, estimate. _Requirements: 1-6_
- [x] 2. `printers.json` (13) and `materials.json` (9). _Requirements: 1.1, 1.2, 2.1, 2.2_
- [x] 3. Profile loaders, custom profiles with filled-in fields, compatibility warnings. _Requirements: 1.3, 2.3-2.5_
- [x] 4. `settings.py`: validation, settings hash, mapping to the risk engine's `PrintSetup`. _Requirements: 3_
- [x] 5. `geometry/simplify.py` and `orient.py`: candidates, scoring, re-check of the top 5. _Requirements: 4_
  - Rotation formula replaced after a property test found it inaccurate near straight up.
  - Search mesh 100k triangles and a sampled hull, to meet the 5 s target (5.5 s -> 2.5 s).
- [x] 6. `rules.py` and `recommend.py`: 28 rules, reasons, material ranking. _Requirements: 5_
  - PLA now outranks PETG for a part with no context (ease 4 costs 6 points).
- [x] 7. `slicer.py`: config writer, run with timeout, G-code totals, waste split, rough fallback, note. _Requirements: 6_
  - Added `layer_gcode = G92 E0`, which PrusaSlicer 2.9.2 requires.
- [x] 8. `toolpath.py`: reader, kinds, per-layer and per-kind numbers, thinning, binary form. _Requirements: 7_
  - Retraction moves no longer counted; raft layers count as adhesion.
- [x] 9. Tests: 58 example tests and 5 property tests (spec 03). _Requirements: all_
- [x] 10. Suite passes in Docker: 164 tests. Orientation 2.5 s on 1.3M triangles; a 1.9 h print's G-code reads in 0.7 s.
