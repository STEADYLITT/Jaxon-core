# ADR-212: the fee is the Jackson sourcing service fee

## Context
Steady corrected the fee in ADR-207/208/209:
- It is **not** a brokerage commission and is **not** paid via Akeem's brokerage.
- It is the **Jackson sourcing service fee**: what Steady's service company charges the
  investor for using Jackson to find and analyze deals she buys herself.
- No contract is assigned or sold to her.
- Wholesaling Jackson's finds to other buyers is a separate flow that goes through Akeem.

## Decision
**One name everywhere.** "Finder fee", "finder/wholesale fee" and "brokerage fee path" are
now "Jackson sourcing service fee" in:
- the waterfall and the memo;
- the Money panel, the ledger and the agreement draft;
- the portal;
- the wholesale panel and its flags;
- the marketing line and the checklist.

"Paid via licensed brokerage", the "brokerage keeps %" setting and the "fee to the
brokerage" ledger kind are removed. The whole fee goes to the payee.

**Editable fee terms per deal** (`PUT /app/flip/deals/{id}/money`, writers only):
- `fee.payee`: Steady's service company. Blank by default. Steady types it, for example
  Steady Ventures LLC or P&A Enterprise.
- `fee.earned_when`: `analysis` (analysis delivered), `approval` (investor approval) or
  `closing` (the default).
- `fee.refund_if_no_close`: on by default. Only a real `true` turns it on.
- `investor_entity`: the investor's entity as it appears on the agreement. Blank shows
  `[INVESTOR LLC]`. The real entity is typed by Steady and never hardcoded.

The agreement draft states:
- who charges the fee;
- that no contract is assigned or sold to her;
- that the fee is a line item off the top, disclosed up front;
- when it is earned;
- what happens if the deal doesn't close.

The funding schedule lists the fee with when it is earned.

**Still off the top, still per deal:** the schedule (10% of the spread, $5k floor, $20k
cap, all editable) or a typed fee on the deal.

**One small note, not a gate:** "Licensing treatment of a per-deal sourcing fee depends on
how it is structured; confirm with Akeem."
- It shows on the Money panel, in the wholesale flags and at the end of the agreement draft.
- It blocks nothing. The agreement draft and the portal share work with a blank payee.

**The wholesale flow stays separate:**
- A deal Akeem wholesales to another buyer shows an assignment fee and the Act 52 note.
- A deal on our structure (the investor buys it herself) shows the sourcing service fee and
  the related-party disclosure.

**Portal (her side):** `fee_name` and `fee_what` replace `fee_path`. Her view still carries no
team names.

## Consequences
- Nothing is sent, charged or published.
- The investor's name and the payee are Steady's to enter. Fixtures use generic names.

## Tests
`tests/test_sourcing_fee.py` covers:
- the defaults;
- payee, when earned, refund, validation, and that "yes" is not a yes;
- writers only;
- the payee in the flags;
- that the note doesn't block anything;
- no "brokerage", "finder fee" or real investor name in the code;
- the Money panel on desktop and phone.

`test_deal_money`, `test_waterfall`, `test_portal`, `test_wholesaler` and `test_re_home` are
updated to the new wording.
