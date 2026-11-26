# Tasks: API, jobs and workspaces

- [x] 1. `db.py` and `auth.py`: workspaces, hashed tokens, the dependency, expiry. _Requirements: 1_
- [x] 2. `limits.py`: rate limits and quotas. _Requirements: 1.6, 2.3, 2.4, 5.8_
- [x] 3. `jobs.py` and `store.py`: Job model, readiness, atomic writes, versions, locks, `update`. _Requirements: 3, 4.3, 5.6, 6_
  - The stored STL is read back with vertices merged, so faces share edges again (STL keeps every triangle
    separate); face order is unchanged.
- [x] 4. Viewer mesh and face map. _Requirements: 3.4_
- [x] 5. `services.py`: upload, list, get, delete, settings, context, scale, analyze, orientations, recommend, slice, profiles. _Requirements: 2-8_
  - `material_chosen` tracked on its own: only changing the material counts as choosing it.
  - Reading a job recomputes its hashes against current prices and custom profiles, so a price change shows as stale.
- [x] 6. Routes and error mapping in `main.py`. _Requirements: 8.2_
- [x] 7. Tests: 40 API tests. _Requirements: all_
  - Checked by breaking the version check, workspace isolation and the slow-step merge in a throwaway copy: each
    made its test fail.
  - The property test for PATCH sequences is not written yet.
- [x] 8. Suite passes in Docker: 204 passed, 2 skipped (the fixture writers, run on demand).
