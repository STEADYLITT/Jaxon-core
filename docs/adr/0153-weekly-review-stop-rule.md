# ADR-153: Weekly review (tried, sold, stop) with the stop rule enforced

## Context
Steady asked for a weekly review in the opportunity engine: what Jackson tried, what sold,
what to stop, with the stop rule enforced, not just shown. The rule (from the Reality test)
is: stop a new idea if there is no real sale after 14 days, or if real spend reaches $20
first.

## Decision
- `jackson_api/weekly_review.py`:
  - `tries()` lists every Reality test: STU on Whop and each Track B idea. For each one it
    gives posts really posted, verified sales and $ in (Whop, Shopify and Stripe revenue
    rows only; a TEST sale is never one), real $ out, and a verdict: keep (it sold),
    running (day N of 14 and $ used), stop, or stopped. STU has no stop rule; the rule is
    for new ideas.
  - `sold()` lists the last 7 days of verified sales by company.
  - `review()` is read only: the three lists, a headline, and what only Steady can do
    (set a Shopify product he published back to draft, then press Start for the next
    idea).
  - `enforce()` applies the rule, and everything it does only stops things:
    - marks the test `stopped`;
    - sets its posts that haven't gone out back to draft (marked "held: stop rule");
    - cancels their queued posting jobs;
    - writes an audit row and a City/feed event, `test.stopped`.
    It is idempotent.
- Enforcement runs automatically in the hourly Track B sales check (the worker). A new
  migration, `0039_stop_rule`, gives the worker `UPDATE (status, updated_at)` on
  businesses and nothing more.
- After a stop:
  - posting is refused for that test, both on the Post press (409 `stop_rule`) and in the
    posting job;
  - the ranking never offers its idea again;
  - pressing Start picks the next idea.
- Console → Ideas shows a "This week: tried, sold, stop" card at the top, and
  `GET /app/review` returns the same data.

## Not changed
Jackson does not unpublish Shopify products or delete pages himself. He lists them for
Steady. Nothing is published, sent or charged.
