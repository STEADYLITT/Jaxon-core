# ADR-188: Flip Deal Desk, part 3: the deal pipeline and the investor fund tracker

## Context
Deals move from found to sold. The investor's $250k is committed deal by deal, each on
her own yes. Steady needs one view of where every deal is and how much of her money is
committed or still available. The view must show real numbers only.

## Decision
`GET /app/flip/board` shows the deals in eight stages: Found, Analyzing, Offer made,
Under contract, Rehab, Listed, Sold, Passed/dead.

`PUT /app/flip/deals/{id}/stage` records what Steady enters:
- the stage;
- her answer (yes or no);
- the money committed;
- the actuals: contract price, rehab spent, list price, sale price.

Money can be committed only after her yes is recorded. The deal keeps a history of its
stages. Editing the analyzer numbers keeps the stage, her answer and the actuals.

`PUT /app/flip/fund` sets the amount she has made available. Steady enters it; it is
never defaulted, and the tracker asks for it until it is set.

Money counts as committed on deals from Offer made to Listed that have her yes and an
amount. Sold and passed deals don't count. The fund shows made available, committed and
available. If more is committed than she made available, it is flagged "Over-committed".

Sold deals with both contract and sale prices show the actual sale minus purchase and
rehab spent. That covers only what was entered, and is labelled so.

The Flip Deal Desk card has the fund tiles and the board. Each deal has a stage, her
answer, committed and actuals fields, and an Update button. Nothing is offered, signed,
sent or charged.

## Tests
test_flip_pipeline covers:
- the stages;
- the fund only from what was entered;
- money can't be committed without her yes;
- committed and available amounts, and the over-commit flag;
- a "no" commits nothing;
- a sold deal frees her money and shows its actuals;
- the stage history, and edits keeping the stage;
- bad input and roles;
- the card on desktop and phone.

## Update (Steady, Dec 7): committed / deployed / available / returned, and a $50k marketing line
- The fund now shows five numbers, all $0 until Steady enters them. The funds arrive on
  Dec 8.
  - **Made available**: the total she has made available.
  - **Committed**: what she said yes to.
  - **Deployed**: what actually went into deals.
  - **Available**: the total minus the larger of committed and deployed on each open deal.
  - **Returned**: what has been paid back to her.
- Committed, deployed and returned each need her recorded yes first. Sold and passed
  deals stop counting against what's available.
- A **marketing budget** sits on its own line and is never mixed with her deal money.
  Steady enters the budget and records each spend after he has paid it: amount, what it
  was for, and an optional test name. Jackson spends nothing and launches nothing.
- New routes: `PUT /app/flip/marketing`, `POST /app/flip/marketing/spend` and
  `DELETE /app/flip/marketing/spend/{id}`.
