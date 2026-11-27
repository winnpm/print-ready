# Requirements: Hosting

## Introduction
PrintReady runs on one EC2 instance in a new AWS account on the free plan, at one public HTTPS address, from the
submission (Dec 4 2026) until judging ends (Jan 29 2027). Judges try it without signing up, so it has to stay up on
its own, stay inside the account's credits, and hold up against strangers who find the URL.

Measured on the dev stack: checking and slicing two copies of a 327k-triangle model peaks at 1.7 GB of memory in the
backend. The development frontend uses about 1 GB; a production build needs far less.

## 1. One public address
**User story:** As a judge, I want to open one link and use the app, so that I don't need to set anything up.
1. The app SHALL be served at one HTTPS address. Plain HTTP SHALL redirect to HTTPS.
2. `/api/*` SHALL go to the backend and everything else to the frontend, on the same address (no CORS).
3. The assistant's streamed replies SHALL arrive as they are written (no buffering in between).
4. Uploads up to the configured size limit SHALL pass through; bigger ones SHALL get the app's plain-language
   "over the limit" message, not a proxy error page.
5. Slow steps (slicing a full plate, the material saver) SHALL NOT be cut off by a proxy timeout before the app's own
   slicer timeout.

## 2. Stays up
**User story:** As the author, I want the app to keep running until judging ends without me watching it.
1. Every service SHALL restart by itself after a crash or a reboot of the instance.
2. A health check SHALL tell whether the backend is up and whether PrusaSlicer is installed.
3. Logs SHALL be rotated so they cannot fill the disk; job data SHALL live on a volume that survives redeploys.
4. Idle workspaces (no use for `WORKSPACE_IDLE_DAYS`) SHALL be removed every day, not only at start-up.
5. Heavy steps (reading and checking an upload, slicing, the material saver) SHALL run at most `HEAVY_JOBS` at a time
   across the server (default 1), so several visitors at once cannot run the instance out of memory. A visitor who
   waits longer than `HEAVY_WAIT_S` (default 90 s) SHALL get "The server is busy. Try again in a minute."

## 3. Cost
**User story:** As the author, I want hosting to cost nothing, and to hear early if that changes.
1. The set-up SHALL fit inside the free plan's USD 100 sign-up credit for the whole period, with a margin.
2. The guide SHALL set up an AWS Budgets alert by email before anything is launched.
3. Burstable instances SHALL use the standard CPU credit mode, so they cannot run up surplus charges.
4. The Claude assistant SHALL keep its existing caps; the guide SHALL also set a monthly spending limit on the key.

## 4. Safe to expose
**User story:** As the author, I want strangers who find the URL to be unable to break the app or abuse it.
1. Only ports 80 and 443 SHALL be open to everyone. SSH SHALL be open only to the author's address (or replaced by
   EC2 Instance Connect).
2. The backend SHALL NOT be reachable from outside except through the proxy.
3. Behind the proxy, the client address used for rate limits SHALL be the one the proxy saw, so a client cannot dodge
   limits by sending its own `X-Forwarded-For` header.
4. The Anthropic key SHALL exist only in the server's `.env` (owner-readable only), never in an image, the repo or
   a log.
5. Production images SHALL NOT contain tests, dev dependencies or a reload watcher.
6. Responses SHALL carry basic security headers (HSTS, no MIME sniffing, no framing by other sites).

## 5. Deploy and check
**User story:** As the author, I want to deploy and redeploy with one command, and know it works.
1. One script SHALL copy the code to the instance, build, and restart, keeping job data and `.env`.
2. A first-boot script SHALL install Docker, add swap, and open the firewall, so a fresh instance needs no manual
   steps beyond launching it.
3. After a deploy, a check SHALL confirm the health endpoint over HTTPS and run the end-to-end smoke test against the
   public address.
4. The guide SHALL list every step the author does by hand in the AWS console, in order.
