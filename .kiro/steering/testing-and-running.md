# Running and testing

The backend runs only in Docker. The host Python is too old, so never run backend code or tests on the host.

```bash
docker compose up --build                       # app :3000, API :8000
docker compose run --rm backend pytest -q       # backend tests
cd frontend && npm run typecheck && npm test    # frontend checks
```

## Never change source files from inside a container
In the compose services, `/srv/app`, `/srv/tests`, `/srv/samples` and `/app` are the real project folders on the
host. Deleting or editing there deletes or edits the project. Experiments that change code (mutation checks,
patches) must run on a copy: mount the sources read-only and copy them to `/work` first, for example
`docker run --rm -v "$PWD/backend/app:/src/app:ro" ... printready-backend sh -c 'cp -r /src/app /work/ && ...'`.

## Rules
- Write tests for geometry code as property-based tests (Hypothesis) where a rule always holds, for example
  "rotating a mesh never changes its volume". Use example tests for fixed behaviour such as sample files.
- A check that crashes must never sink the whole scan. Report what could not be checked.
- Secrets live in `.env` (git-ignored). Never print, copy or commit `ANTHROPIC_API_KEY`.
- Keep the app usable with no API key: the chat assistant reports that it is switched off.
