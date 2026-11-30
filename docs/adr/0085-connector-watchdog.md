# ADR-085: Connector watchdog

## Context
Steady wants Jackson to re-test every LIVE connection once a day and on every deploy. If one turns ERROR, it should raise an alert in the console and on the morning page that names the variable to fix.

## Decision
- **When it runs.** The worker starts a watchdog thread. It runs one pass at start-up, which happens on every deploy or restart, then checks hourly and runs again once 24 hours have passed since the last recorded pass. `WATCHDOG=0` switches it off and `WATCHDOG_CHECK_SECONDS` sets the check interval.
- **What it tests.** Each pass tests every configured connection that is LIVE, or ERROR (so a fix is noticed). It uses the same harmless call as the Test button.
  - MOCK (unconfigured) connections are never called.
  - Each connector is tested once, and the result is recorded per tenant as that tenant's last test (`connector.tested`, `by: "watchdog"`). Because every surface reads the last test, a failure turns the connection ERROR everywhere at once: Connections, the City's LIVE list, the line panels and Launch readiness.
- **When a check fails:**
  - an `alert.raised` event (City ticker, red letters): "… failed its check: check VAR in Railway";
  - a critical console alert while it stays ERROR: "… is ERROR (last check by watchdog): check VAR in Railway";
  - the morning page and email get a **CONNECTION ERRORS** block naming the variables.
- **It never changes anything.** Jackson doesn't set variables or touch Railway. Messages carry names only, never values.

## Consequences
- The Claude check lists models (`/v1/models`), so it costs no tokens. Other checks are the same read-only calls as the Test button.
- Screenshots: `docs/city-shots/31-watchdog/`.
