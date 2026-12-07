# ADR-210: Real Estate is the default Home; City behind a switch; marketing $0 by default

## Context
Steady's priority is the real-estate business: Jackson the wholesaler, Steady's investor LLC
as the end buyer. Home opened on STU's next step and the overnight report, and the City links
sat at the top of every screen. A $50k marketing budget was assumed in the brief, the funnel
plan and the copy, though no such money exists yet.

## Decision
**Home order:**
- A REAL ESTATE section leads Home on every screen size: property intake (ADR-206), the
  Real Estate morning brief (ADR-196), the Flip Deal Desk (ADR-186..209) and the Lead Hub
  (ADR-192).
- An OTHER BUSINESSES section follows with everything that was there before, in the same
  order. On a phone the ONE next step (ADR-156) leads that section.

**City behind a switch (nothing deleted):**
- A per-tenant record `ui:views` (`{"city": false}` by default), versioned like every other
  MemoryRecord.
- `GET /tenants/{t}/app/home` returns `views`.
- `PUT /tenants/{t}/app/views {city: bool}` changes it. Writers only; the value must be a
  real boolean.
- The console sets `body[data-city]`. Every City link carries `city-only` and is hidden
  unless the switch is on. `/city` and all City code stay as they are.
- A "Views" card at the bottom of Home has the switch.

**Marketing $0 by default:**
- The funnel plan default budget is 0, and the budget accepts 0. With 0 the plan's first
  rule says no marketing money is assumed and points at the free sources.
- The brief, its "needs your yes" list and STATUS no longer mention $50k.
- The marketing tracker line reads "$0 until you enter a marketing budget (none is
  assumed)."

**Fee-funded marketing (optional, default 0%):**
- `PUT /app/flip/marketing {fee_pct}` (0–100) sets the share of each Jackson sourcing service fee that
  goes to marketing.
- The share is counted only for deals under contract or later, from the waterfall fee
  (ADR-207). It is an estimate until the fee is paid at closing.
- The tracker shows: Budget, From Jackson sourcing service fees, Spent, Left.

## Consequences
- STU and the other ventures are one scroll down, unchanged.
- Turning the City on is one tick. Turning it off hides links only.
- Nothing is sent, posted, spent or charged.

## Tests
- `tests/test_re_home.py` covers:
  - the City switch: default off, per tenant, writers only, strict bool, `/city` still serves;
  - marketing $0 and fee-funded marketing;
  - Home order and the City toggle, on desktop and phone.
- Updated tests:
  - `test_more_landing` (new order);
  - `test_re_brief` (no $50k);
  - `test_flip_funnel` (default budget 0).
