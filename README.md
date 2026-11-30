# 🎃 PrintReady

**Will your 3D model print? Find out before you waste plastic.**

Drop in a 3D model and PrintReady shows, in plain language, what could go wrong, marked on the part itself. It
recommends how to print it, each setting with its reason, and slices it with a real slicer for the time, plastic and
cost. It is for anyone curious about 3D printing: a hobbyist with a first printer, a student, or a designer who has
never opened a slicer.

**Try it:** <https://52-65-186-49.sslip.io>. No sign-up; your work stays in your browser's workspace.

Built for **Kiroween 2026**, Frankenstein category. MIT licensed.

## What it does
- **Reads the model:** STL, 3MF, OBJ or STEP. It repairs mesh holes and flipped faces, and guesses whether the file
  was drawn in millimetres, inches or metres.
- **Finds print risks:** overhangs, long bridges, thin walls, warping, tipping over, too little bed contact, sealed
  hollows, separate pieces, wrong units, and parts too big for the printer. Each one is coloured on the 3D model,
  with why it fails and what to do.
- **Chooses which way up:** it tries the likely orientations and ranks them by support needed, height and bed
  contact.
- **Recommends settings** for your printer and material (13 printers and 9 materials built in, or add your own),
  from what the part is for: decorative, everyday or load-bearing, indoors, outdoors or hot.
- **Slices it** with PrusaSlicer, headless, for real print time, plastic and cost. You can preview the toolpath
  layer by layer and download the G-code.
- **Has an assistant:** tell it what the part is for in your own words ("it holds a shelf"), and it uses the same
  checks to adjust the plan. It uses Claude with tool use.
- **Four tools for preparing a print:**
  - **Undo** any change, including the assistant's, 20 steps back.
  - **Material saver:** lighter settings that keep what the part needs, both sliced to show the plastic, time
    and cost saved. A change that would add a risk is dropped.
  - **Cut tool:** cut a part that is too big, or give it a flat base. Keep one side, or both as two parts.
  - **Several parts on one plate:** add parts and copies, arrange them automatically or drag them, check for
    overlaps and copies off the bed, and slice the whole plate with each part's share.
- **MCP server:** the same engine inside an AI IDE. Ask Kiro "will this part print?" next to your CAD file.

### A one-minute tour
1. Open the site and pick the **Overhang wedge** sample. Answer "What is this part for?", or skip it.
2. Select a problem in **What could go wrong**: the view turns to look at it.
3. Open **Which way up**, then **Find the best way up**, then **Use this way up**. The overhang goes away.
4. Choose **Slice and estimate**, then **Show print preview**, and drag the layer slider.
5. Try **Use less plastic**, the **✂ Cut** tool on the **Too big** sample, or **+ Add part** and copies for a plate.
6. Ask the assistant "Make it print faster."

## The Frankenstein part
Technologies that were never meant to share a body, stitched into one app:

| Piece | Role |
| --- | --- |
| OpenCascade (OCP) | Turns parametric STEP CAD into triangles |
| trimesh, manifold3d, rtree, SciPy | Repair, measurement, ray casting for wall thickness and supports, cutting |
| PrusaSlicer CLI, headless | Real time and plastic, and the toolpath for the preview |
| Claude, tool use | An assistant that calls the same services as the buttons |
| React Three Fiber | Risks painted on the 3D model, plates you can drag, a layer-by-layer preview |
| FastAPI and SQLite | Workspaces, versioned jobs, undo, rate limits |
| MCP | The same engine, for an AI IDE |

```
Browser (Next.js, React Three Fiber)
   │  https, one address
Caddy ──/api──► FastAPI ──► services.py ──► geometry · risks · planning (PrusaSlicer)
                   ▲              ▲
   Claude agent ───┘              └─── MCP server (Kiro)
```
The web app, the assistant and the MCP server all call one service layer (`backend/app/services.py`), so all
three give the same answer.

## How Kiro was used
The whole app was built in Kiro, spec by spec. Everything is in `.kiro/`.

- **Specs:** nine specs, each with requirements (EARS-style "SHALL" criteria), a design and a task list, built in
  order:
  `01-geometry`, `02-risks`, `03-planning`, `04-api`, `05-web`, `06-assistant`, `07-mcp`, `08-addons`
  (undo, material saver, cut, plates), and `09-hosting`. Each spec was reviewed before any code was written. Live
  runs fed changes back into the specs. For example, the first real assistant session showed that overhangs held
  up by supports were still reported as warnings, which became requirement 8a of `02-risks`.
- **Steering:** `.kiro/steering/` holds the product rules (plain language, no slicer jargon), the architecture
  map, the API contract rules, and how to run and test. One rule came from a mistake: an experiment inside a
  container deleted source files through a mounted folder. The steering now says such experiments run on a
  read-only copy.
- **Hooks:** `.kiro/hooks/` has four:
  - block any write to `.env` or of an API key into a file (before each tool use)
  - type-check the frontend when a source file is saved
  - when `schemas.py` or `types.ts` is saved, ask the agent to bring the other side of the API contract in line
  - run the backend tests after each spec task
- **MCP:** `.kiro/settings/mcp.json` registers the `printready` server. It runs in Docker with the project mounted
  read-only. Its tools are `check_model`, `list_models`, `list_profiles` and `read_purpose`.
- **Property-based tests:** 22 Hypothesis properties check rules that must always hold. Examples:
  - turning a mesh never changes its volume
  - a cut's two halves add up to the original
  - arranged copies never overlap and stay on the bed
  - undoing any sequence of changes restores the start

  The properties were themselves checked with deliberate bugs (mutation checks), to make sure they fail when the
  code is wrong.

## Disclosure: what existed before the Submission Period
The idea comes from an earlier university course project of mine (NUS CDE5302), a printability checker for a
campus maker lab, started on 2026-10-17. **None of its code is in this repository.** PrintReady was rebuilt from
an empty folder during the Submission Period, with a broader audience (anyone curious about 3D printing rather than
one lab's students) and new features. The first commit here is dated 2026-11-26:
```bash
git log --reverse --format='%ad %s' --date=short | head -3
```
Seven files match files in the old project's repository byte for byte:
- three empty `__init__.py` files
- `LICENSE`, `backend/requirements.txt` (the dependency list), and the hooks `guard-secrets`, `typecheck-frontend`
  and `backend-tests-after-task`

All seven were written on 2026-11-25, inside the Submission Period, while I was tidying the old repository, and
then reused here.

The in-app assistant uses Claude (Anthropic). Kiro was the development tool throughout.

## Run it yourself
Requires Docker Desktop.
```bash
cp .env.example .env        # add ANTHROPIC_API_KEY; only the chat assistant needs it
docker compose up --build   # app on http://localhost:3000, API on :8000
```
Pick a sample on the start page, or drop in a file from `samples/`.

### Use it from Kiro (MCP)
Open this folder in Kiro. The `printready` server in `.kiro/settings/mcp.json` starts by itself. Then ask, for
example:
> Use printready to check samples/02_overhang_wedge.stl. It's a shelf bracket that holds 2 kg.

No API key is needed for the MCP server.

### Tests
```bash
docker compose run --rm backend pytest -q                    # 318 backend tests, 22 of them property-based
docker run --rm -v "$PWD/frontend:/app" -w /app node:22-bookworm-slim npx vitest run   # 41 frontend tests
docker run --rm --network printready_default --ipc=host -v "$PWD/frontend:/app" -w /app \
  -e BASE_URL=http://frontend:3000 mcr.microsoft.com/playwright:v1.65.1-noble npx playwright test   # browser tests
```

### Hosting
The demo runs on one AWS t3.small (free plan) behind Caddy, from `docker-compose.prod.yml`. `deploy/README.md` is
the step-by-step guide, and `deploy/deploy.sh <server IP> <ssh key>` deploys and then runs the browser tests
against the public address.

The hosted demo has these limits, to keep the small server and the Claude budget safe:
- models up to 30 MB and 400,000 triangles
- one heavy step at a time across the server
- assistant messages capped per hour and per day

## Layout
```
backend/app/   geometry/ risks/ planning/ profiles/ agent/ routes/   services.py  mcp_server.py
frontend/      app/ components/ lib/ test/ e2e/
samples/       eleven small models that each show one problem
deploy/        Caddyfile, first-boot, deploy and check scripts, the hosting guide
.kiro/         specs/ steering/ hooks/ settings/mcp.json
```

## License
MIT. See `LICENSE`.
