# ADR-104: The Jackson app: mobile-first tabs and Home

## Context
Steady wants the back-end console to feel like the old Base44 Jackson app: dark, simple,
mobile-first, easy to read. The classic console had grown into one very long page.

## Decision
- The console opens on a bottom tab bar (top on desktop): **Home, Ideas, Ops, Spend,
  More**. "More" is the full classic console, unchanged; the tab is kept in the URL hash
  (`/console#ideas`), so links and the back button work.
- **Home** (`GET /app/home`):
  - Jackson's top message: what he found (the latest scan's real summary and date) and
    what he recommends (the top sourced idea with its reason and next step, or the
    approvals waiting, or "run a scan"), with MOCK chips naming missing keys;
  - KPI tiles: real revenue this month (— with a note when no revenue source exists),
    agents working of all agents, sourced ideas in 30 days, waiting on your yes;
  - recent activity: the last 12 rows of the work timeline (ADR-093).
- Large type, high contrast, one column on phones; the classic console's tests run under
  `#more`.

## Consequences
Ideas, Ops and Spend fill their tabs in the following PRs.
