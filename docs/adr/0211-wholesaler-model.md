# ADR-211: Jackson is the wholesaler; the investor LLC is buyer #1

## Context
Steady clarified the model:
- Jackson (the AI wholesaling company) finds and contracts the deals.
- Steady's investor LLC is the end buyer.
- Other cash buyers can take the deals Steady passes on, so the fund is never the limit.

Before this, the Deal Desk saw each deal only as a flip. The seller drafts said "we buy with
our own money" and the funnel said we never assign. Under this model both are wrong.

## Decision
**Wholesaler stages.** The pipeline board (ADR-197) adds the wholesaler's view, with real
counts only:
- lead → analyzed → skip traced → contacted → seller conversation → offer;
- under contract (with the right to assign) → assigned / closed to a buyer → rehab → sold.

"Assigned / closed to a buyer" is a new outcome a person logs. Rehab and sold come from the
Deal Desk.

**Two price views per deal** (`GET /app/flip/deals/{id}/wholesale`):
- **Wholesaler view:** contract price to the seller, the fee (the Jackson sourcing service fee on our
  structure, or a typed assignment fee), the spread (ARV − contract − rehab) and the fee as
  a % of the spread.
- **Buyer view:** all-in cost including the fee, ARV, rehab, profit after the fee and her
  return, ROI and the investor's return %.
- **THIN FLIP** is flagged when any of these is true:
  - the fee is over 25% of the spread;
  - there is no spread;
  - the buyer loses money;
  - team profit is under Steady's minimum;
  - ROI is under the buy box minimum.

**BUY BOX** (`GET/PUT /app/flip/buybox`): buyer #1 is the investor LLC. Steady edits:
- counties;
- contract-price range and ARV range;
- most rehab;
- least ROI;
- property types.

Each deal is checked against it with fit / miss / unknown. A county that isn't known
counts as unknown, not a miss. Other buyers on the list (ADR-195) are matched too.

**Conflict and disclosure flags** (on the deal, in the memo, in Preview/Approvals):
- **Related party:** the buyer is the investor LLC; the fee and who receives it (Jackson,
  owned by Steady and Akeem). A `[RELATED-PARTY DISCLOSURE ... LAWYER-VERIFY]` line.
- **Licensing:** Akeem holds a PA license, and Act 52 may apply. This is a lawyer-verify
  note, not legal advice.
- **Fee split:** shows NOT AGREED until Steady records it (literal yes only, ADR-208).
- The investor memo gets a "Who receives the fee (related party)" section.

**Right to assign in every seller draft:**
- letters, texts, call scripts, postcards, the email default and the funnel page all say
  we contract with the right to assign;
- each carries a `[RIGHT-TO-ASSIGN ... LAWYER-VERIFY]` placeholder;
- "with my own money" and "we never assign" are gone.

**New optional deal inputs:** `assignment_fee`, `property_type`, `county`.

**ADR-203 and ADR-205 are leaner:**
- no $50k anywhere;
- spend asks need a typed budget or a % of Jackson sourcing service fees;
- the test plan is sized to the money there is.

## Consequences
- Nothing is sent, offered, assigned or charged. Every legal line is a bracket for the
  lawyer.

## Tests
`tests/test_wholesaler.py` covers:
- the two views on the $100k/$40k/$10k/$240k fixture;
- thin flip;
- the assignment fee on a split deal;
- buy box fit, miss and unknown, validation and roles;
- other buyers;
- the related-party, Act 52 and split flags and the memo section;
- right-to-assign wording;
- the wholesaler stages;
- the console panel on desktop and phone.
