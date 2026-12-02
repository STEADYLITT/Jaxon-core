# ADR-128: Whop selling starts now (final correction)

## Status
Accepted. This supersedes the "past sales" parts of ADR-126 and ADR-127.

## Context
Steady's final word: Steady Trades University has never had Whop sales. The earlier sales
were made somewhere else. Selling on Whop starts now, so 0 members and $0 is correct
today. The webhook matters because the first real sale should show within seconds.

## Decision
- **Whop tile:** with no rows and no failed sync it says "No sales on Whop yet: selling
  starts now", plus what the last sync checked. It is an ERROR only when the last sync
  failed, and then it quotes Whop's reason. The company-id sync fix from ADR-127 stays.
- **Reality Track A:** no "before the test" or past-sales numbers. Sales count verified rows
  from the test's start.
- **First-run webhook step:** Track A's first step is "Whop webhook ready". It is done when
  `WHOP_WEBHOOK_SECRET` is set and one verified call has arrived ("Send a test event"
  counts). The step says exactly what to do in Whop and Railway.
- **The first sale lights up Home within seconds.** Home listens to the City's event
  stream (`/city/stream?from_now=true`). On `revenue.recorded` or `member.joined` it shows
  "New sale: $…" and refreshes. The City already lights up from the same event.
- **Stream fix:** the stream now announces where it starts (`id: N`), so a reconnect
  resumes from there and an event landing between reconnects isn't missed.

## Test
`test_live_sale_ui.py`: a signed `payment.succeeded` webhook arrives while Home is open,
and "New sale: $49.00" shows within 15 seconds.
