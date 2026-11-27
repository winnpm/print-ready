# Running and testing

The backend runs only in Docker. The host Python is too old, so never run backend code or tests on the host.

```bash
docker compose up --build                       # app :3000, API :8000
docker compose run --rm backend pytest -q       # backend tests
cd frontend && npm run typecheck && npm test    # frontend checks
```

## Production stack (spec 09)
`docker-compose.prod.yml` runs Caddy, the frontend and the backend from the `prod` image stages. Test it locally over
plain HTTP on :8080, with t3.small-like memory limits, before deploying:
```bash
docker compose -f docker-compose.prod.yml -f deploy/compose.small-test.yml --env-file deploy/test.env up -d --build
docker run --rm --network printready-prod_default --ipc=host -v "$PWD/frontend:/app" -w /app \
  -e BASE_URL=http://caddy mcr.microsoft.com/playwright:v1.65.1-noble npx playwright test
```
Deploy with `deploy/deploy.sh <server IP> <ssh key>` (steps in `deploy/README.md`). Server settings live in
`.env.production` (git-ignored), never in the repo.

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
