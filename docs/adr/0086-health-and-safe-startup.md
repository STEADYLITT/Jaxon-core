# ADR-086: Health and deploy awareness, and a crash-safe start-up

## Context
Steady wants:
- a status tile showing the last deploy and whether the app restarted unexpectedly;
- a start-up that shows a clear error naming the missing or bad variable, instead of crashing.

## Decision
- **Deploy identity.** The API and the worker report which deploy and commit they are running. These come from the platform's own non-secret `RAILWAY_DEPLOYMENT_ID` / `RAILWAY_GIT_COMMIT_SHA` / `RAILWAY_GIT_BRANCH` when present. They also report when they started. `/health` includes this.
- **Unexpected restarts.**
  - Every worker start records `worker.started`, and a clean stop (SIGTERM, as on a deploy) records `worker.stopped`.
  - A start whose previous record is another start means the last run ended unexpectedly (a crash or a kill).
  - A start with the same deploy id as the one before means it restarted without a new deploy.
  - `GET /system` returns:
    - API started-at and deploy;
    - worker alive (from its real heartbeat), started-at, deploy and commit;
    - how the last run ended, and unexpected restarts in the last 7 days;
    - any start-up problems.
- **The tile.**
  - **Console:** a System line under the core status ("Deploy abc1234 · API up 2 h ago · worker alive · …"), amber when the worker is offline or restarted unexpectedly.
  - **City:** the same line under the LIVE list, on desktop and phone.
- **Crash-safe start-up.**
  - **API.** In production, a failed preflight check no longer crashes the API. It starts in "not ready" mode:
    - `/health` says `not_ready`;
    - `/startup` lists each failed check with the variable names that fix it;
    - every other route answers 503 with the same list, and the console and City show a plain page.
    - It still fails closed: no tenant data is served until it's fixed and redeployed.
  - **Worker.** Without `WORKER_DATABASE_URL`, the worker logs one clear line naming the variable and where to set it, then waits and checks again every 5 minutes instead of crash-looping.
- **Names only.** Jackson never sets a variable or touches Railway.

## Consequences
- Screenshots: `docs/city-shots/32-health/` (system line in console and City; the not-ready page).
