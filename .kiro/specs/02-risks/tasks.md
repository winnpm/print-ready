# Tasks: Risk engine

- [x] 1. Schema types `Severity`, `RiskType`, `Risk`, `RiskReport`. _Requirements: 1.2, 1.4_
- [x] 2. `context.py`: `PrintSetup` with defaults, `CheckContext` with cached helpers. _Requirements: all_
- [x] 3. `engine.py`: run checks, error capture, time budget, sorting, stable ids, face cap, summary. _Requirements: 1_
- [x] 4. `regions.py`: connected regions, outline, rectangle sides. _Requirements: 7.3, 8.1_
- [x] 5. `basic.py`: build volume, units, mesh errors. _Requirements: 2, 3, 4_
- [x] 6. `bodies.py`: separate pieces, sealed cavities. _Requirements: 5, 6_
- [x] 7. `overhang.py`: overhangs and bridges. _Requirements: 7, 8_
  - Bridge span redefined (Requirement 8.2) after a cantilever test showed the rectangle rule was wrong.
  - Points spread on a grid after a 30 mm gap measured as 20 mm.
- [x] 8. `thickness.py`: thin walls by short ray segments. _Requirements: 9_
  - Replaced trimesh's ray caster, which ran out of memory on 1.3M triangles.
- [x] 9. `stability.py`: bed contact, tipping, slender parts, warping. _Requirements: 10, 11, 12_
- [x] 10. `samples/make_samples.py` and the 11 generated sample files. _Requirements: testing_
- [x] 11. Tests: 50 example tests (incl. every sample from code and from disk) and 4 property tests. _Requirements: all, 13_
- [x] 12. Suite passes in Docker (101 tests with spec 01). 1.3M triangles in 6.6 s, peak 1.1 GB (target 15 s).
