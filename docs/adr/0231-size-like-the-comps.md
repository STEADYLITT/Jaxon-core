# ADR-231: a house with no size on record is sized like its sold comps (and says so)

## Context
"Jackson finds the deal and says BUY, profit $X." A York sheriff lead whose own living area
isn't in the county record stayed MAYBE ("type the sqft") even when the county had 5+ sold
comps nearby that do record theirs. Steady said he doesn't want to type numbers. Also: a
lead's verdict never passed the ARV's basis, so an Adams lead (ARV from raw sale prices,
no living areas) read "high confidence" when the rule says it can't be.

## Decision
- When the house's size is missing and at least 3 comps record theirs, Jackson assumes the
  house is the comps' median size (rounded to 50 sqft). The house's own `sqft` stays empty:
  nothing is written as if it were a fact.
- Every number says it: the ARV source ("...assuming this house is about 1,400 sqft like them
  (its size isn't in the county record)"), the rehab source ("...on an assumed 1,400 sqft"),
  the one line ("rehab $Y (estimate, size assumed about 1,400 sqft)"), a risk line ("Size
  assumed: ... get the real size before you bid") and **low** confidence, always.
- Sale-price ARVs (Adams) pass their basis to the verdict, so they are never high confidence.
- Typing the real size replaces the assumption on the next research run.

## Guardrails
No number is made up: the size comes from the county's own sold-home records, and it is
labelled an assumption everywhere it is used. Nothing is sent, bought or offered.

## Tests
`test_re_assumed_size.py`: the median rule; a York lead with no size gets a verdict that says
"size assumed" with low confidence and the right max offer; a lead with its own size is
unchanged (high confidence); an Adams sale-price ARV is never high confidence.
`test_screens_read_right.py`: 47 Pine Rd now shows its sized verdict (5 checked: 3 BUY).
