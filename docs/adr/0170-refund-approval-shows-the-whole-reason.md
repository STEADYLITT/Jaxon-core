# ADR-170: a refund's approval shows the whole reason

## Context
The Refund Desk (OpModel P2) asks Steady before a refund is marked approved. Its approval
cut the customer's reason at 200 characters and didn't say what his yes does.

## Decision
- The approval shows the amount, the customer, the whole reason (or "(none given)") and
  one line saying what a yes does: the refund is only marked approved, and Steady issues
  the money where the payment was taken.
- It is `always_ask`. Refunds were already `payment`, which always asks and is never
  covered by a Launch.

## Consequences
- Steady sees every word before he approves a refund. Jackson still never moves money.
