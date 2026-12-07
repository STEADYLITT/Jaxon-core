# ADR-186: Flip Deal Desk, part 1: the deal analyzer

## Context
Steady and his partner Akeem, a licensed agent, flip houses in Pennsylvania with a
private investor's $250k. The investor sees each deal with its own return % and says
yes or no to it. They need the numbers run the same way every time, from their own
estimates.

## Decision
`flip.py` and `routes_flip.py` (`/app/flip/...`) take the numbers Steady and Akeem type:

- address;
- asking price and offer;
- ARV and rehab;
- buying closing costs, monthly holding and months;
- selling %, other costs and target profit;
- investor terms: either a profit split, or interest and points, plus her money in and
  her minimum return.

From those inputs Jackson computes:
- max offer by the 70% rule (0.70 × ARV − rehab);
- max offer, profit-first (ARV − target profit − every cost);
- total cost, projected profit and margin;
- ROI on the cash in the deal;
- the investor's projected profit, return % and annualized %;
- your side's profit.

The default target profit is 15% of ARV. It is labelled as a default for them to change.

Thin or losing deals are flagged:
- the price is above either max offer;
- profit is under the target or the margin is under 10%;
- rehab is over 30% of ARV;
- the hold is longer than 9 months;
- the investor's return is under her minimum;
- inputs are missing. A blank cost counts as $0 and is called out, because a blank makes
  a deal look better.

The verdict is "loses money", "thin" or "works on these estimates". It is never "good
deal".

Rule Zero:
- every input is labelled as the user's estimate;
- nothing is looked up or invented: no comps, ARVs or prices;
- BatchData stays untouched and MOCK.

A Pennsylvania transfer-tax note tells them to put their share in closing costs. Every
result says it is not a promise of a return.

Deals are saved as MemoryRecord versions with key `flip:deal:<id>`. Edits supersede the
old version, so the history is kept. Each deal has a stage, which the pipeline board uses
(ADR-188). Viewers can read; only writers save. Nothing is offered, sent, called, bought
or charged.

The Home card "Flip Deal Desk (Pennsylvania)" has the form, "Run the numbers", "Save
deal" and the saved deals.

## Tests
test_flip_analyzer covers:
- exact split and interest math;
- the investor-minimum flag;
- loss, blank-cost and heavy-rehab flags, and a clean deal with no flags;
- bad inputs refused;
- save, edit, remove and roles;
- the card on desktop and phone.
