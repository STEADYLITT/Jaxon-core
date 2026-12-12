# ADR-233: a passed sheriff sale is not a BUY; a BUY says when the sale is

## Context
Sheriff-sale leads carry a sale date, but the verdict ignored it. A lead whose sale was last
week could still read "BUY ... if you win it at $77,000", and Home ranked it among today's
best deals, though there was nothing left to bid on. A live BUY didn't say when to show up.

## Decision
- No asking price and a sale date before today: the call is PASS with "its sheriff sale was
  Dec 1, 2026 and that date has passed. If the sale was postponed, update the date and
  Jackson checks it again." The verdict carries `sale_passed: true`. No profit is claimed.
- A BUY with an upcoming sale date ends with "Sheriff sale Dec 20, 2026 (in 8 days)." or
  "Sheriff sale is today."
- A typed price is a real price: the sale date doesn't change that verdict.
- The verdict uses the same "today" as Home (passed in from `simple`).

## Guardrails
Wording and the call only. Nothing is bid, sent, bought or offered.

## Tests
`test_re_sale_date.py`: a passed sale is PASS with the exact line; a BUY names the date
(8 days, 1 day, today); a typed price or no date changes nothing; `for_lead` reads the
lead's sale date.
