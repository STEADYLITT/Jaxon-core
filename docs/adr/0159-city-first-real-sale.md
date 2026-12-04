# ADR-159: The City shows the first real sale

## Context
Steady asked for the City to show the first real sale as a visible event, with
sound-off confetti and the amount, using only verified events. Until now a sale was the
same gold beam and ticker line as any other `revenue.recorded` event.

## Decision
- **The server decides what "first" means, from the event log.** New `city.sale()` emits
  every verified sale (the Whop webhook, the 15-minute Whop check and the hourly Shopify
  check all call it). It marks the event `first_sale: true` only if all of these hold:
  - the source is a payment provider (Whop, Shopify or Stripe) and the sale has its
    provider reference;
  - there is no earlier verified sale event;
  - it is the only real provider-verified revenue row. An old sale that a backfill found
    (counted, but it lights nothing up) still counts as earlier, so a later sale is never
    called the first.

  TEST sales (rehearsal), manual entries and estimates never qualify. The event log is
  append-only, so it happens once.
- `GET /tenants/{t}/city/state` gains `first_sale`: `{event_id, amount_cents, source, at,
  business_id}` from that marked event, or null. Client share views don't show it.
- **City:**
  - A live first-sale event opens a full-screen overlay: **FIRST REAL SALE**, the real
    amount, "Verified by Whop/Shopify/Stripe" and the time. It also shows CSS confetti
    (90 pieces, drawn the same way from the event id), a gold ring at the plaza, and
    "FIRST REAL SALE" in the ticker line.
  - Tap, Esc, or 20 seconds closes it (paused while the pointer is on it).
  - If the City is opened within 24 hours of the sale and it hasn't been seen on this
    device, it opens once.
  - Replaying that day shows it again.
  - A small "First real sale: $X" badge stays at the top after that.
- **No sound.** The overlay has no audio of any kind (a test checks the source). With
  reduced motion, the overlay shows the amount without confetti.
- The front end checks the same rule as the server (`isFirstSale`: the marker, a
  provider source and a reference), so nothing else can set it off.

## Not changed
Nothing is posted, sent or charged. No new tables, migrations or Railway changes.

## Tests
- `tests/test_first_sale_city.py`:
  - marked once with the real amount, and manual or blank-reference sales never are;
  - a fresh sale after a backfilled one is not first;
  - the webhook sale reaches the snapshot, a TEST sale doesn't, and a repeat isn't
    doubled;
  - a Shopify first order;
  - the browser overlay on desktop and phone: a TEST sale shows nothing, then a real sale
    shows the amount and confetti, with no audio; close it, reload, and it doesn't come
    back but the badge stays;
  - reduced motion: the amount with no confetti.
- `apps/city/test/city.test.ts` (5 new):
  - which events count;
  - the ring and ticker text;
  - live celebrate and dismiss;
  - open within a day, but not when older or in a client view;
  - no audio in the overlay.

Screenshots: `docs/console-shots/159-first-sale/`.
