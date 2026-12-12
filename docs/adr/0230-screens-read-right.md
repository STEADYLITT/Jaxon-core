# ADR-230: the screens read right (overnight pass, Dec 12)

## Context
Steady is away until Sunday and asked for a pass through every screen: fix anything
broken, confusing or showing wrong numbers. The live app needs Steady's Clerk sign-in, which
this build machine can't reach, so the pass ran the real console against the real API with
realistic rows: two York sheriff leads (county comps), two Dauphin sheriff leads (no free
comps), one typed address, plus the QA crawl's STU and reality-test data. Desktop and phone.
No page errors, no failed calls and no sideways scrolling. These read wrong:

1. Home said "4 on the list: 2 BUY, 3 MAYBE, 0 PASS" (5 verdicts: the typed address counts
   too), and the header called sheriff leads "deals".
2. Sheriff addresses shouted: "BUY: 45 PINE RD YORK PA 17401 - ...".
3. A MAYBE with two gaps ran them together: "...the daily run does it Rehab: ...".
4. Dauphin/Cumberland/Franklin leads said "comps not looked up yet; the daily run does it".
   Without RentCast the daily run never looks there, so that was untrue.
5. A York lead with comps but no living area on record said "ARV: 6 public comp(s)": not a
   reason.
6. "What the MAYBEs are missing" cut a reason off mid-word ("...; ty").
7. Under two BUY cards, Send to investor said "No deal is ready to send yet."
8. The Real estate screen told Steady to "type the ARV there" (he said: never make me type it).
9. Lead scores showed as a bare number next to the address.
10. More: the last first-sale step said "the posts are out" while nothing was posted.
11. Ideas: "This week: 3 real sale(s)" sat over "STU 0 real sale(s)": two windows, unlabelled.

## Decision
- The count reads "5 checked: 2 BUY, 3 MAYBE, 0 PASS"; the header says "lead(s)".
- One display rule, `niceAddr` (console) and `re_verdict.street_of` (the line): a sheriff
  list's '45 PINE RD YORK PA 17401' shows as '45 Pine Rd, York, PA 17401' and the line says
  'BUY: 45 Pine Rd - ...'. Stored addresses are unchanged.
- Each gap in a MAYBE ends with a full stop.
- The no-comps reason is the true one for the county: "Dauphin County doesn't publish sale
  prices for free; Jackson fills the ARV in once RentCast (paid) is connected", and still
  "the daily run does it" where the run does look (York, Adams, Philadelphia, or RentCast on).
- Comps found but no living area: "6 sold comp(s) nearby, but this house's living area (sqft)
  isn't in the county record, so Jackson can't size the ARV; type the sqft". No comps at all:
  "no sold homes nearby in the county records".
- Reasons are kept whole (220 characters, cut only at a sentence).
- Send to investor, when BUYs exist: "Nothing sent yet. Press Send to investor on a BUY above:
  you see a preview first, and nothing goes until you approve it."
- The Real estate note: those counties say MAYBE until RentCast is connected; you can still
  type a number you trust.
- Scores read "score 32".
- The last first-sale step says "Waits for the step above" until a post is really out.
- A test's own line says "Since the test started: ...".

Also: two ADRs had the number 228 (the deal verdict and the Whop sync fix, merged the same
night). The Whop one is renumbered ADR-229; nothing else changed in it.

## Guardrails
Display and wording only, plus the no-comps reason. No number is invented or changed: every
max offer, profit and comp is the same as before. Nothing is sent, posted, bought or offered;
no key, account or Railway setting is touched.

## Tests
`test_screens_read_right.py` (desktop and phone): opens Home, Real estate, More, All real
estate & businesses, Ideas, Jobs & runs, Spend and Approvals with those rows; no page errors,
no failed calls, no sideways scrolling, and checks each item above. Updated:
`test_re_verdict.py` (the line starts 'BUY: 45 Pine Rd - '), `test_simple_home.py` (header).
