# Tasks: Add-ons (undo, material saver, cut tool, plates)

## A. Undo
- [x] A1. `UndoEntry`, the stack on the job, mesh backups, `services.undo`. _Requirements: A1-A4_
- [x] A2. Every changing service pushes an entry with a label. _Requirements: A1, A2_
- [x] A3. `POST /undo`, assistant tool `undo_last_change`, Undo button with the label. _Requirements: A3, A5_
- [x] A4. Tests: 8 example tests and a property test (any sequence of changes, undone, gives back the start);
      the smoke test undoes with the button and with Ctrl+Z. _Requirements: A_

## B. Material saver
- [x] B1. `planning/saver.py`: candidate rules, drop rules that add a risk. _Requirements: B1-B3_
- [x] B2. Slice both, report savings, `apply`; API, assistant tool, card. _Requirements: B4-B6_
- [x] B3. Tests: 8 example tests and a property test (proposals only ever lighten and keep the limits);
      checked that removing the risk re-check fails its test; the smoke test finds, applies and undoes savings.
      Applying reuses the proposal's slice, so no second slice is needed. _Requirements: B_

## C. Cut tool
- [x] C1. `geometry/cut.py` with manifold3d, plane from print position to model frame. _Requirements: C1, C2_
- [x] C2. Service: keep one side or both; undo; API. _Requirements: C3-C5_
- [x] C3. Viewer: plane, position slider, buttons. _Requirements: C1, C6_
- [x] C4. Tests: 11 example tests and a property test (any rotation, axis and position: both pieces closed,
      volumes add up, the lower piece reaches the plane). The property test found that re-processing Manifold's
      output could open holes when the plane passes through vertices; the output is now kept as it is.
      Keep both waits for D. _Requirements: C_

## D. Several parts on one plate
- [x] D1. `Part` model, storage, migration of single-part jobs. _Requirements: D1, D2_
- [x] D2. Arrange, plate checks, per-part risks and orientations. _Requirements: D3-D6_
- [x] D3. Slicing the plate with per-part time and plastic. _Requirements: D7_
- [x] D4. API, assistant tools, parts strip, Move parts, copies. _Requirements: D2, D4, D8_
- [x] D5. Tests and the smoke test update.
