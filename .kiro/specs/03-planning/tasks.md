# Tasks: Profiles, orientation, settings and slicing

- [ ] 1. Schema types for profiles, settings, context, orientation, recommendation, estimate. _Requirements: 1-6_
- [ ] 2. `printers.json` and `materials.json` with sources noted for each number. _Requirements: 1.1, 1.2, 2.1, 2.2_
- [ ] 3. Profile loaders, custom profiles with filled-in fields, compatibility warnings. _Requirements: 1.3, 2.3-2.5_
- [ ] 4. `settings.py`: validation, settings hash, mapping to the risk engine's `PrintSetup`. _Requirements: 3_
- [ ] 5. `orient.py`: candidate directions, scoring, full re-check of the top 5. _Requirements: 4_
- [ ] 6. `rules.py` and `recommend.py`: rule table, reasons, material ranking. _Requirements: 5_
- [ ] 7. `slicer.py`: config writer, run with timeout, G-code reader, waste split, rough fallback, simplification. _Requirements: 6_
- [ ] 8. Tests: example and property tests as listed in the design. _Requirements: all_
- [ ] 9. Run the suite in Docker; time the orientation search on 1M triangles; fix failures.
