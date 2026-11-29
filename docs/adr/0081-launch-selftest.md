# ADR-081: An end-to-end Launch self-test in the sandbox, and skipping a blocked step

## Context
Steady asked for one full Launch, run in the sandbox from idea to approved to built to drafted, and a report of where it breaks.

## Decision
- **The self-test.** `tests/test_launch_selftest.py` runs a realistic 4-step Launch with no outside keys. It plays Steady: when a step waits on him, it presses Done for a human step and Skip for a missing key. It records every stage. It runs in CI on every PR, and its findings are in `docs/SELFTEST.md`.
- **Fix for the one bug it found.** Pressing Done on a step blocked by a missing key retried the same step forever, so a Launch could never get past a key Steady doesn't want to connect yet.
  - `POST /launches/{id}/steps/{step}/skip` (owner only) records the step as "skipped by Steady", audits it, and continues the plan. Nothing is done for that step.
  - Jackson's home shows **Skip** next to **Done** on each ask.
- **Other breaks are written up, not changed here:**
  - writing steps wait for publishing keys before they even draft;
  - venture plans have no build step.
  - Both change what a Launch can do, so they are proposed next work.

## Consequences
- Screenshots: `docs/city-shots/27-selftest/`.
