# ADR-088: The daily Money page and the weekend post drafts (STU)

## Context
Steady wants a growth push for the BLACKFRIDAY and REPLAY1 weekend, using only real Whop data:
- a daily **Money page** (sales, members, codes, what to do next);
- drafts for the next three days of posts, waiting in Approvals.

## Decision
- **Money page** (`GET /money`; on Jackson's home under the offer form). It defaults to Steady Trades University, otherwise the first Courses business. It shows:
  - today's Whop sales and revenue, and each of the last 7 days (`RevenueEntry`, source `whop`);
  - members: active, lapsed, and new this week (`WhopMember`);
  - the codes Steady is running and the time left. How often each code was used is **"not read"**, because Jackson doesn't read Whop promo codes yet (ADR-080).
  - **What to do next:** plain rules over those numbers, never forecasts. For example: "codes end within 36 hours: approve today's post", "N lapsed members: approve the comeback email", "no sales today though there were earlier this week: check the checkout link", "no Whop sales in 7 days: check WHOP_API_KEY / WHOP_WEBHOOK_SECRET".
- **Three days of posts** ("Draft the next 3 days of posts" → `POST /money/posts`, owner only). One draft per day, each its own run so all three wait in Approvals as public-post approvals:
  - a countdown;
  - the last day;
  - a thank-you after the codes end, which doesn't mention a code.
  - Each draft carries the real Whop numbers.
  - Approving records the draft only; nothing is posted from here.

## Consequences
- Screenshots: `docs/city-shots/34-money/`.
