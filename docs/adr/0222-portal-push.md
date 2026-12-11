# ADR-222: Push to the Base44 investor portal; deals within a price-plus-rehab cap

## Status
Proposed. Code written and tested with mocked HTTP; not deployed or connected.

## Context
ADR-209 built a pull API for the investor portal. The Base44 app that was actually built
(Heartline Investments) is a push receiver: it exposes `jackson-sync` (POST) and
`seller-leads` (GET), both guarded by `X-Jackson-Token` = its `JACKSON_SYNC_TOKEN` secret,
and it computes funding, return, total back and tax from purchase + rehab + fee and the
return percent. Nothing in Jackson pushed to it or read its leads.

Steady also asked for "properties within $150,000 including rehab, ranked by profit".

## Decision
- `portal_push.py`: MOCK until `BASE44_SYNC_URL` and `JACKSON_SYNC_TOKEN` are set. Steady
  presses Sync; it sends presented deals whose money is in, mapped to Base44's stages.
  Purchase carries the buying closing costs and rehab carries buffer, extra funding and
  any holding she funds, so Base44's sum equals Jackson's funding total; a mismatch is not
  sent. Never sends ARV, comps, sale price, split, team profit or actuals. Refused under
  Global Stop. Each sync is logged (time, per-deal result), token never stored.
- Seller leads: read into the Lead Hub as the existing `seller_form` list; name and phone
  are dropped (address, condition, how soon kept). Re-reads merge by address.
- `deal_cap.py` + `GET /app/flip/under-cap?cap=`: Deal Desk deals whose price (offer, else
  asking) + rehab fit the cap, best estimated profit first. Default cap $150,000.

## Consequences
- The ADR-209 pull API stays; the runbook leads with the push.
- Turning it on needs the Base44 app published, the secret set on both sides and her
  investor id saved. Those are Steady's steps.
