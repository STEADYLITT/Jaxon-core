# ADR-208: The money on each deal: fee path, three-way split, ledger, tax, refi-hold, agreement

## Context
- Superseded in part by ADR-213: escrow events need an owner or admin to confirm them, payouts and rollovers keep principal and return apart, the fee is earned at purchase closing by default, and the agreement is the fixed-return draft.
- Superseded in part by ADR-212: the fee is the Jackson sourcing service fee, charged by Steady's service company; nothing goes through a brokerage.
- Each deal pays three parties: the investor, LLC 1 (fee entity) and LLC 2 (rehab/sale entity). Steady and Akeem each own part of both LLCs.
- Steady wants:
  - every dollar tracked per deal for the CPA;
  - an estimate of the tax to set aside;
  - a keep-and-refinance option;
  - a one-page agreement draft for the lawyer.

## Decision
`deal_money.py`, on top of the waterfall (ADR-207). It applies only to flat-terms deals.

- **Fee path:**
  - The memo says "Fee paid via licensed brokerage".
  - The fee's lawyer gate is now a small, non-blocking [LAWYER-VERIFY] note about the disclosure wording.
  - An optional "brokerage keeps %" applies (default 0).
- **Split:**
  - LLC 1 gets the fee less the brokerage share.
  - LLC 2 gets team profit after costs, less the fee.
  - Each LLC's Steady/Akeem % is editable (default 50/50; the two must total 100).
  - It shows **NOT AGREED** until Steady records that everyone agreed. Only a literal `true` counts, and the time is stored.
- **Ledger:**
  - One account per deal.
  - Typed kinds in and out: funding, fee to the brokerage, purchase, closing, rehab draws, holding, selling, the payout, distributions to each LLC, other.
  - Dates can't be in the future. Amounts must be positive. Up to 500 entries.
  - A running balance, and CSV for the CPA. Typed text is neutralized against spreadsheet formulas.
  - Only what Steady enters.
- **Tax set-aside:** an ESTIMATE per person, not tax advice: "we set aside; we do not withhold".
  - Federal bracket placeholder 24%.
  - SE 15.3% on 92.35%, or none for an S-corp with a payroll note.
  - PA 3.07%, local EIT 1%.
  - Transfer tax shown for both sides (buy and sell).
- **Refi-hold:**
  - Payoff = her principal + return, prorated past 60 days.
  - Loan = appraisal (default ARV) × LTV (default 75%), less closing costs (default 3%).
  - Cash left or short, and seasoning.
  - The payment and cash flow appear only once Steady types the lender's rate, the rent and taxes/insurance. Nothing is assumed.
- **Agreement DRAFT** (`agreement.md`), marked DRAFT and not for signature, with lawyer brackets throughout. It covers:
  - the parties, property and funding with a draw schedule (default 40/40/20);
  - the fee through the brokerage, the flat return and the timeline (prorated if held longer: lawyer to confirm);
  - low-sale terms under the personal guarantee, and who pays overruns;
  - Akeem's dual-role disclosure;
  - records, and a securities-question bracket.
- **Routes** under `/app/flip/deals/{id}/`: `money` (GET/PUT), `ledger` (POST/DELETE), `ledger.csv`, `agreement.md`.
- **Console:** "Money" on each flat deal.

## Consequences
- The investor portal (a separate Base44 app) reads these numbers through the API in ADR-209.
