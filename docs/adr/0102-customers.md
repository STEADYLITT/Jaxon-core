# ADR-102: Customers on the Money page (owner only)

## Context
With real purchase history on Whop members (ADR-098), the next most useful real-data step
is to show who STU's customers are, so Steady knows whom to thank and whom to win back.

## Decision
`GET /money/customers` (owner only; anyone else gets 403) returns, from real Whop history:
- top spenders (total paid, number of purchases);
- the most recent buyers (product, amount, when);
- lapsed members who spent the most, the people worth a personal note.
Names are exactly as Whop sent them; a member without one shows as "member <id> (no name
from Whop)". The Money page shows it folded under "Customers (owner only)". History
starts from the payments Jackson has recorded (sync and webhook), and says so.

## Consequences
Read-only, no new calls to Whop.
