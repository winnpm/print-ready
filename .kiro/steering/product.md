# Product: PrintReady

PrintReady tells anyone who is curious about 3D printing whether their 3D model will print, and how to
print it. The user may be a hobbyist with a first printer, a student, or a designer who has never opened
a slicer. Never assume they know slicer words.

## What it does
- Reads a model (STL, 3MF, OBJ, STEP), repairs it, and checks the units.
- Shows a 3D view with every risk highlighted on the part.
- Recommends orientation and FDM settings, each with a plain-language reason.
- Gets print time and filament from a real slicer (PrusaSlicer, headless).
- Offers ways to save material (find solid filler, cut a part) and to arrange several parts on one plate.
- Has an assistant (Claude) that adjusts the plan from what the user says about the part.
- Has an MCP server so Kiro can check a model from the editor.

## Rules for every change
- Text a user reads is plain language: say why a risk fails and what to do about it.
- Printers, materials and prices come only from `backend/app/profiles/`. Users may add their own profile.
  Anything outside the built-in list is labelled "custom" wherever it appears.
- Never show a number the geometry code or the slicer did not produce. If a value is an estimate from a
  rule, say so.
- No account is needed. Each browser gets its own private workspace.
- The app must work with no Anthropic key. Only the chat assistant needs one.

## Why this is a "Frankenstein" project
It joins pieces that do not usually meet: CAD files (STEP via OpenCascade), mesh geometry, a real slicer
run headless, a WebGL viewer, an AI agent that calls the same services as the REST API, and an MCP server
that lets an AI IDE inspect a part.

## Hosting
Live at https://52-65-186-49.sslip.io: one t3.small in ap-southeast-2 (Sydney), behind Caddy, from
`docker-compose.prod.yml`. It must stay up until judging ends on Jan 29 2027. Redeploy with
`deploy/deploy.sh 52.65.186.49 ~/.ssh/printready.pem`; settings are in `deploy/.env.production` (git-ignored).

