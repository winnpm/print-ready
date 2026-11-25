# Tasks: Risk engine

- [ ] 1. Schema types `Severity`, `RiskType`, `Risk`, `RiskReport`. _Requirements: 1.2, 1.4_
- [ ] 2. `context.py`: `PrintSetup` with defaults, `CheckContext` with cached helpers. _Requirements: all_
- [ ] 3. `engine.py`: run checks, error capture, time budget, sorting, stable ids, face cap, summary. _Requirements: 1_
- [ ] 4. `regions.py`: connected regions, area, span. _Requirements: 7.3, 8.1, 8.2_
- [ ] 5. `basic.py`: build volume, units, mesh errors. _Requirements: 2, 3, 4_
- [ ] 6. `bodies.py`: separate pieces, sealed cavities. _Requirements: 5, 6_
- [ ] 7. `overhang.py`: overhangs and bridges. _Requirements: 7, 8_
- [ ] 8. `thickness.py`: thin walls by ray casting. _Requirements: 9_
- [ ] 9. `stability.py`: bed contact, tipping, slender parts, warping. _Requirements: 10, 11, 12_
- [ ] 10. `samples/make_samples.py` and the generated sample files. _Requirements: testing_
- [ ] 11. Tests: per-sample expectations, example tests, property tests, crashing check. _Requirements: all, 13_
- [ ] 12. Run the suite in Docker, check timing on a 1M-triangle mesh (target under 15 s), fix failures.
