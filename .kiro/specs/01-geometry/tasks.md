# Tasks: Geometry

- [ ] 1. Project scaffold: Dockerfile, compose, requirements, FastAPI app with a health route. _Requirements: all_
- [ ] 2. Shared types in `schemas.py`: `Units`, `UnitsGuess`, `MeshStats`, `RepairReport`. _Requirements: 2.4, 3.1, 4.1_
- [ ] 3. `errors.py` and `load.py`
  - [ ] 3.1 Extension check, size limit, content sniffing. _Requirements: 1.3, 1.4, 1.5_
  - [ ] 3.2 STL, 3MF, OBJ via trimesh, scenes concatenated. _Requirements: 1.1, 1.6_
  - [ ] 3.3 STEP via OpenCascade tessellation. _Requirements: 1.2, 4.4_
- [ ] 4. `repair.py` with report. _Requirements: 2.1 to 2.6_
- [ ] 5. `measure.py`: stats, bodies, unit guess. _Requirements: 3, 4_
- [ ] 6. `transform.py`: rotation check, placement, scaling. _Requirements: 5, 6_
- [ ] 7. Tests: example tests and property tests as listed in the design. _Requirements: all_
- [ ] 8. Run the suite in Docker and fix failures.
