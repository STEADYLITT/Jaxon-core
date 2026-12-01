# ADR-096: STU's week plan: who to contact, what to post, what to offer

## Context
Steady: turn the weekend into a week. From real Whop data, a daily next-actions list on the
Money page (who to contact, what to post, what to offer), with drafts in Approvals.

## Decision
`GET /money/week` builds the next 7 days from real Whop member rows:
- **Contact**: members whose access renews or ends that day (`period_end`), members who
  joined 1 or 3 days earlier (check-in), the lapsed once mid-week (comeback). Each line
  names the real count and member ids.
- **Post**: a rotating weekly plan anchored on real facts (never invented results or
  testimonials).
- **Offer**: the codes while they run; then a renewal reminder on days members are due,
  and the comeback on the lapsed day.

"Draft today's actions" (`POST /money/week/today`, owner only) queues one run per
action of today; each is written by Claude when LIVE (ADR-090) and waits in Approvals
(posts as public_post, messages as outbound_campaign). Nothing is sent or posted. Whop
gives member ids, not emails, so contact drafts are for Steady to send from Whop or
Discord.

## Consequences
At most a handful of fast Claude calls a day, inside the monthly cap and the cost guard.
