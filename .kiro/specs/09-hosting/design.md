# Design: Hosting

## Instance and cost
Free-plan accounts can only launch these types: t3/t4g/t8i/t9g micro and small, c7i-flex.large, m7i-flex.large.
The plan ends when the USD 100 sign-up credit is used up, and the account then closes, so the credit has to last
from launch (about Nov 30) to Jan 29 2027: about 62 days, or 1,490 hours.

| Option | Memory | Rough cost for 62 days (us-east-1) | Fits USD 100? |
| --- | --- | --- | --- |
| **t3.small** (chosen) | 2 GiB + 4 GiB swap | instance ~31 + public IPv4 ~7.5 + 20 GB gp3 ~3.5 = **~42** | Yes, with ~58 to spare |
| c7i-flex.large | 4 GiB | instance ~126 + IPv4 ~7.5 + 20 GB gp3 ~3.5 = **~137** | No: needs earned credits, or a paid plan |

Prices are the on-demand rates at the time of writing. The guide says to check them in the console before launch.
t3.small with a 1.7 GB peak means swap may get used on big models. To keep that rare:
- `HEAVY_JOBS=1`: one upload check, slice or saver run at a time on the whole server.
- `MAX_TRIANGLES=400000`: memory grows with triangles, not file size (a zipped 3MF holds far more per MB than an
  ASCII STL), so detail is capped by triangle count. It is read from the file before parsing where the format allows
  (binary and ASCII STL, OBJ, and a 3MF's unzipped size, which also stops zip bombs) and checked on every result.
  `MAX_UPLOAD_MB=30` then only has to leave room for bulky formats.
- Measured on the live t3.small at 396,896 triangles: upload and check 24 s, slicing 2 copies 45 s, material saver
  50 s; peak 1.4 GB memory plus 1.9 GB swap, no restart. A model over the cap gets a plain "simplify it" message.
- The CPU credit mode is standard: when CPU credits run out, the instance slows to its baseline instead of billing
  for surplus credits.

If the author earns the extra credits, or switches to a paid plan with a budget alert, the same files run on
c7i-flex.large with `MAX_UPLOAD_MB=100` and `HEAVY_JOBS=2`. Nothing else changes.

Region: us-east-1 (cheapest, and closest to most judges). OS: Ubuntu 24.04 LTS (free-tier eligible AMI, Docker from
the Ubuntu archive).

## Address and HTTPS
- Caddy in front, holding ports 80 and 443. It gets and renews certificates by itself (Let's Encrypt, with ZeroSSL
  as Caddy's built-in fallback).
- With no domain, the address is the Elastic IP through sslip.io, e.g. `https://3-91-12-34.sslip.io`. sslip.io
  resolves that name to that IP, so no DNS set-up is needed. `SITE_ADDRESS` can be set to a real domain later.
- Elastic IP, so the address survives a stop and start.

```
Internet -> :443 Caddy -> /api/*  -> backend:8000 (FastAPI, PrusaSlicer)   [internal network only]
                       -> else    -> frontend:3000 (next start)              [internal network only]
```
Caddy routes `/api/*` itself instead of going through Next's rewrite, so uploads, SSE and long slices meet only one
proxy. Settings: `flush_interval -1` (SSE passes through unbuffered), read and write timeouts of 330 s (above
`SLICER_TIMEOUT_S` = 300), and a request-body backstop of twice `MAX_UPLOAD_MB` (the app gives its own message at
the real limit). Compression only on frontend responses, never on the SSE stream. Headers: HSTS, `nosniff`,
`X-Frame-Options: DENY`, `Referrer-Policy: same-origin`, and the `Server` header removed.

## App changes
- `auth.client_address`: with `TRUST_PROXY=1`, use the **last** `X-Forwarded-For` entry, the one Caddy wrote. Today
  it takes the first, which the client controls. Caddy also replaces the header from untrusted clients, so the
  backend is safe either way.
- `limits.HeavyGate(HEAVY_JOBS, HEAVY_WAIT_S)`: a semaphore around `upload`, `add_part`, `slice_job` and
  `material_saver`. Re-entrant per thread, because the saver calls `slice_job`. A timeout raises `TooMany`
  (existing 429 handler) with "The server is busy. Try again in a minute."
- Lifespan starts a task that runs `remove_idle_workspaces` every 24 h in a worker thread.
- `/api/health` adds `"slicer": true|false`.

## Images and compose
- Backend Dockerfile stages: `base` (system packages, `requirements.txt`), `dev` (dev requirements and tests, the
  current image), `prod` (base and `app/` only, uvicorn without reload, one worker, because rate limits live in
  memory).
- Frontend Dockerfile stages: `dev` (current), `build` (`next build` with `output: "standalone"`), `prod`
  (`node server.js`, non-root user).
- `docker-compose.prod.yml`: caddy, frontend, backend. `restart: unless-stopped`; json-file logs at 10 MB x 3; volumes
  `jobdata`, `caddy_data`, `caddy_config`; only Caddy publishes ports. Backend gets `.env` and `TRUST_PROXY=1`,
  `HEAVY_JOBS`, `MAX_UPLOAD_MB`. The samples are copied into the prod image.
- The dev `docker-compose.yml` stays as it is (`target: dev`).

## Deploy
- `deploy/first-boot.sh` (EC2 user data): installs `docker.io` and `docker-compose-v2`, adds the `ubuntu` user to
  the docker group, makes a 4 GiB swap file, and creates `/opt/printready`.
- `deploy/deploy.sh <host>`: rsync the repo (without `.git`, `.env`, `node_modules`, `.next`, test output) to
  `/opt/printready`, then `docker compose -f docker-compose.prod.yml up -d --build` over SSH, then the check. The
  first time, it copies a `.env` the author points it at, with mode 600, and never prints it.
- `deploy/check.sh <url>`: `curl` the health endpoint over HTTPS, then the Playwright smoke and assistant tests with
  `BASE_URL=<url>`. The assistant test scripts its own replies, so it spends no Claude credit.
- `deploy/README.md`: the console steps in order: account on the free plan, budget alert, key pair, security group,
  launch (t3.small, Ubuntu 24.04, 20 GB gp3, standard credits, user data), Elastic IP, Anthropic spending limit,
  then `deploy.sh`.

## Testing
- Unit: the last-hop client address, the gate (limit, re-entry, timeout message), and the health field.
- The prod compose stack run locally with `SITE_ADDRESS=http://localhost:8080`, with the e2e tests run against it
  through Caddy. This covers SSE through the proxy, uploads, and a full slice.
- After going live: `deploy/check.sh https://<address>`.
