# ADR-187: Flip Deal Desk, part 2: the investor deal memo

## Context
The investor says yes or no deal by deal, on each deal's own return %. Each deal needs a
one-page memo with the numbers she cares about. The memo must not promise returns.

## Decision
`flip.memo_md(deal)` builds the memo from the saved deal (ADR-186). It has:
- the address;
- the ask: her yes or no, her money in and her terms;
- a numbers table: price, ARV (marked as our estimate), rehab, closing, holding,
  selling, interest and points, total cost, projected profit, her projected return % and
  $, the per-year figure, and the 70% rule max;
- the rehab scope, or a marked placeholder;
- the timeline;
- risks: the analyzer's flags, four standard flip risks and the loss-sharing note;
- what-ifs, recomputed from the same inputs: ARV 10% lower, rehab 20% over, the sale 3
  months later. No new numbers are invented;
- Yes / No checkboxes;
- a closing line: projections from our own estimates, not a promise of any return, money
  can be lost, nothing is final until a signed written agreement.

`GET /app/flip/deals/{id}/memo.md` downloads it.

`POST /app/flip/deals/{id}/memo` puts it in Preview as an email draft (kind `memo`).
Jackson never sends email (`email_is_yours`). There is one memo per version of the
numbers: if the numbers change, the older memo is marked rejected and the new one takes
its place.

The memo passes every Preview rule: no income claims, no guarantees, no hype.

The deal rows on the card have "Download memo" and "Memo to Preview".

## Tests
test_flip_memo covers:
- every number, the what-ifs and the closing line are present, with no promise words;
- all Preview rules pass;
- interest terms and the missing-scope placeholder;
- the Preview draft can't be posted;
- new numbers make a new version;
- viewers can't prepare a memo;
- the card buttons work on desktop and phone.

## Update (Steady, Dec 7): projected return, repayment, guarantee placeholder
- The opening line states her **projected** return % and dollars, and the timeline. The
  word "projected" is always used; nothing is promised.
- A **Repayment** section takes the arrangement Steady types in the new "How she gets
  repaid" field. If he leaves it blank, Jackson writes the plain shape of the terms, with a
  bracketed note to confirm the order and deadline:
  - split: her money back first, then her share, from the sale proceeds at closing;
  - interest: her money back plus interest and points.
- A **Personal guarantee** section holds only the marked placeholder
  `[LAWYER-APPROVED GUARANTEE WORDING]`. Steady's lawyer writes that promise; Jackson never
  does.
