# ADR-227: Jackson finds the comps itself, and says exactly why when it can't

Status: accepted (December 2026)

## Context

Steady watched the Real Estate screen and said it isn't what he wants: he doesn't want to
type an ARV or a rehab. Three things were broken:

1. Every sheriff lead said "needs price, ARV and rehab" and "RentCast didn't answer
   (HTTPStatusError)". The code caught the error and kept only its class name, so nobody
   could tell a wrong key from a plan without API access, a used-up month, or an address
   RentCast doesn't know. Each failed lead was also marked "researched", so it was never
   tried again, and the batch kept calling RentCast after the first refusal.
2. Typing "4109 gettysburg rd" gave "Not added: 422: address: the property's street
   address". The "Run the numbers" button sent only the lower form's fields; the address
   was typed in the top box. The lower form also required an ARV and a rehab.
3. The Deal Desk used the sheriff judgment (what the owner owes) as the asking price.

Sheriff lists also write addresses without commas ("45 PINE RD YORK PA 17401"), so the
street used to find the house in county records included the town, and never matched.

RentCast facts (developers.rentcast.io, read Dec 12, 2026): the free Developer plan has 50
requests a month; paid plans add a monthly fee and a per-request charge over the plan's
limit; every key is limited to 20 requests a second. ADR-226 recorded Growth at $199/mo
for 5,000 lookups, $0.03 each after. 212 sheriff leads need more than the free 50.

## Decision

- RentCast's answer is kept and explained: the HTTP status, RentCast's own message (the key
  is masked if it ever appears), and the cause in plain words. 401: the key is wrong, has
  quotes or spaces, or the account has no active API subscription. 402/403: billing or the
  plan. 429: too many lookups, or the month's are used up. 404/400: this one address.
  5xx: RentCast's server. A network failure says so.
- A settings or service problem (401, 402, 403, 429, 5xx, network) stops the daily run
  after one call, leaves the lead unresearched so the next run tries again, and is saved as
  the "last problem" that the Deal Desk's comps line shows with its date. A good lookup
  clears it. An address RentCast doesn't know is skipped for that lead only.
- Leads that failed the old way ("didn't answer (HTTPStatusError)") are tried again.
- The daily run checks the soonest sheriff sales first and up to 60 leads a run (was 20),
  still inside RENTCAST_MONTHLY_CALLS.
- The key is read without surrounding quotes or spaces.
- Any address is accepted. With no ZIP or state, or no known county, the Census Bureau's
  free geocoder places it: first as typed, then with ", PA", then by street and state; a
  match in Steady's counties wins a tie. The full address it found ("4109 Gettysburg Rd,
  Camp Hill, PA 17011") and its county are saved. When it can't be placed, the address
  stays as typed and nothing is guessed. RentCast is always sent the town and state.
- The lower form needs only the address. Without a price, ARV or rehab it adds the
  property and Jackson finds the comps (Philadelphia, York, Adams free records; RentCast
  elsewhere when connected); it goes to the Deal Desk once there's a price. The button
  falls back to the address typed in the top box.
- Typed addresses now get comps in every county (they were MOCK outside Philadelphia), and
  RentCast's value for the house itself is kept as "market value", with its source and date.
- A sheriff judgment is a lien line ("owes $X on the judgment, a lien, not a price"), never
  the asking price. With no price, the desk shows the 70% max offer.
- A street without commas ends at its first street suffix (ST, RD, AVE...).

## Consequences

- The real cause of the RentCast failure shows on the Deal Desk after the next run; if it
  is a 401, Steady fixes RENTCAST_API_KEY in Railway (or turns on an API plan).
- Nothing is bought: lookups stay inside RENTCAST_MONTHLY_CALLS.
- Tests fake RentCast and the geocoder (tests/test_re_comps_fix.py).
