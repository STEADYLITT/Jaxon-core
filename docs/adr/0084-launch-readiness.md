# ADR-084: Launch readiness, so Steady can finish his keys fast

## Context
Steady wants one place that says, for every Launch step and every connection:
- exactly which variable unblocks it;
- whether it is LIVE or MOCK;
- three plain steps to fix it.

## Decision
- **`GET /readiness`** (any member). It returns names only, never values.
  - **Each Launch step kind** has a state:
    - READY: runs now;
    - DRAFTS ONLY: writes drafts now, and publishing waits (ADR-083);
    - BLOCKED;
    - YOU: only Steady can do it.
  - Each step also lists its missing variables, grouped by connection, each with three steps:
    1. where to get the key in that service;
    2. "In Railway, Jaxon-core, Variables add: X";
    3. "Come back to Connections and press Test".
  - A store build is BLOCKED until `shopify.drafts` is granted, and says so.
  - **Each connection** shows its mode (LIVE / MOCK / ERROR, from the connector's real status and last test) and the same three steps when it isn't LIVE.
- **Console.** A "Launch readiness" panel next to Connections, with a summary line and every connection under "Every connection".
- **City.** "Launch readiness →" under the LIVE list opens the same view as a panel.
- **Read-only.** Jackson never sets or reads a variable's value, and never touches Railway.

## Consequences
- Screenshots: `docs/city-shots/30-readiness/`.
