# Design: Web app

## Stack
Next.js 15.5 (App Router, client components for the workspace), React 19, three.js 0.187 with React Three Fiber 9
and drei 10, TypeScript 5.x, Vitest for unit tests, Playwright for one end-to-end smoke test. Runs in Docker on
Node 22 (the host has Node 18, too old for Next 15). No CSS framework: CSS modules with a small set of design tokens.

## Layout
```
┌──────────────┬──────────────────────────────────┬──────────────────────┐
│ My parts     │  Viewer                          │  Risks card          │
│  + New part  │  [Solid|See-through|Preview] fit │  Orientation card    │
│  part list   │                                  │  Settings card       │
│              │  (layer slider in Preview)       │  Estimate card       │
│              ├──────────────────────────────────┤                      │
│              │  Assistant (later spec)          │                      │
└──────────────┴──────────────────────────────────┴──────────────────────┘
```

## Files (`frontend/`)
| Path | Holds |
|---|---|
| `app/page.tsx` | creates or reuses the workspace, renders `Workspace` |
| `components/Workspace.tsx` | page state: current job, selected risk, view mode; data loading |
| `components/PartsList.tsx`, `DropZone.tsx`, `IntakePanel.tsx` | parts, upload, the "what is it for" questions |
| `components/viewer/Viewer.tsx` | canvas, camera, bed, controls, fit to view |
| `components/viewer/PartMesh.tsx` | the mesh with per-face severity colours and the selected risk |
| `components/viewer/ToolpathView.tsx` | line segments with draw range, kind colours and visibility |
| `components/cards/*.tsx` | Risks, Orientation, Settings (+ custom profile dialog), Estimate |
| `lib/api.ts` | typed client, token, retry on 409, errors as messages |
| `lib/types.ts` | mirror of `backend/app/schemas.py` and the job model |
| `lib/geometry.ts` | placement (mirror of `geometry/transform.placed`), face colours |
| `lib/toolpath.ts` | decode the binary toolpath into typed arrays per layer |
| `lib/severity.ts` | colours, icons and words per severity |

## Key decisions
- **Placement in the browser** mirrors the backend: rotate about the centroid, drop to z = 0, centre on x and y. Unit
  tests compare it with numbers produced by the backend for the samples (fixtures written by a backend test).
- **Face colours:** a non-indexed buffer geometry so each face can have its own colour; risk faces get the severity
  colour, the selected risk's faces get an outline colour and the rest dim.
- **Print preview:** segments are sorted by layer (they come that way), uploaded once as one `LineSegments` geometry
  with a colour attribute; the slider sets `drawRange` to the end of the chosen layer, so moving it costs no upload.
  Kind visibility is done by a per-vertex alpha attribute updated only when a kind is toggled.
- **Z-up:** the scene uses +Z up to match the backend, setting `camera.up`.
- **Data flow:** React state plus small hooks (`useJob`, `useMesh`, `useToolpath`); no global store library.
- **Severity colours:** critical red, warning amber, info blue, each paired with an icon (octagon, triangle, circle)
  and the word.

## Testing
- Vitest: `geometry.ts` placement matches the backend fixtures; `toolpath.ts` decodes a fixture written by the
  backend and its layer ranges match the header; `api.ts` retries once on 409 and surfaces `detail` messages;
  Risks card renders severity words and icons; stale banners appear when hashes differ.
- Playwright smoke test against the running stack: open the app, load the overhang sample, answer the intake, see
  an overhang risk, select it, apply the best orientation, slice, open Print preview and move the slider, download
  the G-code. Run as `npm run e2e` with the stack up.
- Manual check of Requirement 3.6 and 8.2 with a 300k-triangle mesh and a 1M-move toolpath, numbers recorded here.
