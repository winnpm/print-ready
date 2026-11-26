# Tasks: Profiles, orientation, settings, slicing and print preview

- [ ] 1. Schema types for profiles, settings, context, orientation, recommendation, estimate. _Requirements: 1-6_
- [ ] 2. `printers.json` (12) and `materials.json` (9). _Requirements: 1.1, 1.2, 2.1, 2.2_
- [ ] 3. Profile loaders, custom profiles with filled-in fields, compatibility warnings. _Requirements: 1.3, 2.3-2.5_
- [ ] 4. `settings.py`: validation, settings hash, mapping to the risk engine's `PrintSetup`. _Requirements: 3_
- [ ] 5. `geometry/simplify.py` and `orient.py`: candidates, scoring, re-check of the top 5. _Requirements: 4_
- [ ] 6. `rules.py` and `recommend.py`: rule table, reasons, material ranking. _Requirements: 5_
- [ ] 7. `slicer.py`: config writer, run with timeout, G-code totals, waste split, rough fallback, note. _Requirements: 6_
- [ ] 8. `toolpath.py`: reader, kinds, per-layer and per-kind numbers, thinning, binary form. _Requirements: 7_
- [ ] 9. Tests: example and property tests as listed in the design. _Requirements: all_
- [ ] 10. Run the suite in Docker; time the orientation search and the toolpath reader; fix failures.
