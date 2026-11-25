# Tasks: Geometry

- [x] 1. Project scaffold: Dockerfile, compose, requirements, FastAPI app with a health route. _Requirements: all_
- [x] 2. Shared types in `schemas.py`: `Units`, `UnitsGuess`, `MeshStats`, `RepairReport`. _Requirements: 2.4, 3.1, 4.1_
- [x] 3. `errors.py` and `load.py`
  - [x] 3.1 Extension check, size limit, content sniffing. _Requirements: 1.3, 1.4, 1.5_
  - [x] 3.2 STL, 3MF, OBJ via trimesh, scenes concatenated. _Requirements: 1.1, 1.6_
  - [x] 3.3 STEP via OpenCascade tessellation. _Requirements: 1.2, 4.4_
- [x] 4. `repair.py` with report. _Requirements: 2.1 to 2.6_
- [x] 5. `measure.py`: stats, bodies, unit guess. _Requirements: 3, 4_
- [x] 6. `transform.py`: rotation check, placement, scaling. _Requirements: 5, 6_
- [x] 7. Tests: 41 example tests and 6 property tests (60 random cases each). _Requirements: all_
- [x] 8. Run the suite in Docker and fix failures. 47 passed. One failure was a test bug (the size tuple's third
  side was larger than the one under test), fixed in the test.
