# ADR-175: Wojo-style ad test plans per Steady Ventures offer

## Context
Steady asked for marketing plans per Steady Ventures offer: the AI missed-call and lead
follow-up bundle, custom builds and the AI sales coach. He wants them in Wojo Media's style:
- many creatives;
- small tests;
- kill losers and scale winners;
- public sources only;
- everything as drafts for his approval.

ADR-162 has one plan for the whole business and a single $70 Meta test.

## Decision
`offer_tests.py` holds one test plan per offer:
- the audience, the promise and the price (ESTIMATE, or [PRICE] for custom builds);
- the landing page and a compliance line;
- four angles × three formats = 12 creatives per offer.

Every offer has the same starting rules for Steady to confirm:
- $10 a day for 7 days ($70), paused;
- round 1 tests one creative per angle;
- kill after $10 with no consult request;
- round 2 splits the budget 70/20/10;
- scale is +20% every 3 days at or under his target cost, each raise its own yes;
- stop at $70 with no booked consult;
- judge on booked consults.

One offer runs at a time, the pilot offer (missed-call) first. Sources are Wojo Media's
public posts plus the FTC, FCC and price pages already cited in ADR-162.

Plans and drafts:
- `GET /app/marketing/tests` returns the plans and real counts (0 launched, $0 spent).
- `GET /app/marketing/tests.md` downloads the plans.
- `POST /app/marketing/tests/prepare` puts round 1 (4 per offer, 12 in all) in Preview.

Round 1 drafts:
- They are held, so they can never be posted as organic posts.
- They carry the booking-link placeholder.
- Launching a paused ad test stays its own yes.

A Home card, "Steady Ventures sales kit", shows the three offers, the counts and the two
buttons.

## Tests
test_offer_tests covers:
- three offers, 12 unique creatives each, the $70 budget and the rules;
- Wojo sources;
- no percentages in hooks;
- [PRICE] on custom builds;
- held drafts refused with `held`;
- the download;
- a viewer can't prepare;
- the Home card on desktop and phone.

The marketing and pilot suites pass.
