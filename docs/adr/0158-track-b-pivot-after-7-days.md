# ADR-158: Track B pivot proposal after 7 days with no sale

## Context
Steady asked: if a Track B test has had no sale in 7 days, Jackson should auto-draft a
pivot proposal (a new price, a new hook or a new idea) for his approval, following the
stop rule. The stop rule (ADR-153) stops a test with no real sale after 14 days, or at
$20 of real spend. Until now nothing happened at the halfway point.

## Decision
- New `jackson_api/pivot.py`. The hourly Track B check (`reality_sales`, which already
  enforces the stop rule) drafts the proposal under these conditions:
  - the running test is on day 8 or later;
  - it has no verified sale (Shopify, Whop or Stripe revenue rows; a TEST sale never
    counts);
  - it doesn't already have a proposal.

  There is one proposal per test. It is saved as a `pivot.proposed` run event, plus a City
  and activity event.
- The options come from real rows only:
  - **New price:**
    - the idea's own price, about 40% lower, never below $5, and marked as a test price,
      not a forecast;
    - Jackson rewrites the unposted post drafts (both versions) to say it, and records the
      new price on the idea;
    - Steady changes the price on the Shopify draft product himself.
  - **New hook:** the unposted drafts switch to their version B, which passed the same
    checks. This is only offered when there is a B.
  - **New idea:**
    - the current test is stopped now, using the stop rule's own `stop_test`: posts held,
      posting jobs canceled, audit row, City event;
    - the next ranked sourced idea starts, never the current one or a stopped one, with a
      fresh 14 days and $20.
  - **Keep going:** nothing changes.
- **The clock never restarts.** A price or hook change runs on the same test, so the stop
  rule still fires on day 15 with no sale, or at $20. Only a new idea is a new test. The
  card says this.
- Home shows a **Track B: pivot?** card with the four options. Steady presses **Pick
  this** and confirms (`POST /app/pivot/decide`, owner only, one pick per proposal).
  Every change resets those drafts to "needs your Post", so nothing goes out without Post.
  The pick is saved (`pivot.decided`) and audited, and the card then shows what changed
  and what is left for Steady.
- `weekly_review.enforce` now uses the shared `stop_test()`.

## Not changed
Nothing is posted, sent or charged. Jackson doesn't change Shopify prices. No new tables,
migrations or Railway changes.

## Tests
`tests/test_pivot.py` (9):
- no proposal before day 8, or after a real sale;
- one proposal with all four options from real data;
- a new price rewrites both versions and needs Post again, and there is one pick only;
- a new hook switches to B;
- a new idea stops this test and starts the next;
- keep changes nothing, and the stop rule still fires on day 15;
- the hourly check drafts it and keeps running;
- non-owners can't pick;
- the Home card on desktop and phone, including a pick from the page.

The `test_weekly_review.py` tests still pass. Screenshots: `docs/console-shots/158-pivot/`.
