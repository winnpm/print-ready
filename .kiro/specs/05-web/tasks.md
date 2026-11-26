# Tasks: Web app

- [x] 1. Frontend scaffold: Next 15.5, TypeScript, Vitest, Dockerfile (Node 22), compose service. _Requirements: all_
  - PostCSS pinned to 8.5.33 with an npm override (`npm audit`: 0 findings) instead of moving to Next 16.
- [x] 2. `lib/types.ts`, `lib/api.ts`, workspace creation and token. _Requirements: 1.1, 9.3_
  - The browser calls `/api` on the page's own address; Next forwards it to the backend (`BACKEND_INTERNAL_URL`).
    One origin, no CORS, one public URL when hosted.
- [x] 3. Layout, parts list, drop zone with samples, upload progress and errors. _Requirements: 1, 10, 11_
  - Samples come from the backend (`GET /api/samples`, `POST /api/jobs/sample`), so they live in one place.
- [x] 4. Viewer: bed, controls, fit, placement, face colours, selected risk, see-through. _Requirements: 3_
  - Found in the browser: overhangs face down, so from the default view their colour was hidden and unlit.
    Fixed with a light from below, and selecting a risk now turns the camera to look along its faces' normal.
- [x] 5. Risks card with scale action and not-checked note. _Requirements: 4_
- [x] 6. Intake panel and Settings card with reasons, materials, custom profiles. _Requirements: 2, 6_
  - The Settings card's button was renamed "Suggest settings": two buttons both said "Recommend settings".
  - After a new orientation the old reasons are marked out of date (they said supports were needed when they
    no longer were).
- [x] 7. Orientation card. _Requirements: 5_
  - Fetching orientations saves them with the part (a new version), so the app reloads the part afterwards;
    otherwise the next change got a 409 and a retry.
- [x] 8. Estimate card, G-code download, stale handling, auto re-check. _Requirements: 7, 9_
- [x] 9. Print preview: toolpath decode, draw range slider, legend, kind toggles. _Requirements: 8_
- [x] 10. Tests: 34 Vitest tests and the Playwright smoke test (`e2e/smoke.spec.ts`), which passes with no console errors.
- [ ] 11. Accessibility and performance.
  - Done: every control is a native button, select or input with a label; severity always has an icon and a
    word; colour tokens chosen for AA contrast (ratios noted in `globals.css`, not measured with a tool);
    no horizontal scrolling at 768 px.
  - Not checked: frame rate with a 300,000-triangle mesh (Requirement 3.6) and slider response on 1M moves
    (Requirement 8.2). The test browser draws in software (no GPU), so its numbers would mean nothing. Check on
    a real machine.
  - Not checked: a full keyboard-only pass and a screen reader pass.
