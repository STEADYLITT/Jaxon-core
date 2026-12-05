# ADR-166: an invoice reminder asks with the exact email

## Context
After ADR-165, an audit of every path that sends something outward found one where Steady
said yes without seeing the words: the Reminder (ADR-068) for an overdue invoice. Its
approval said only "invoice reminder to Pat for INV-7 ($120.00, 31 days late)". The email
text was written after the yes, and the request did not set `always_ask`.

The rest of the audit found no gap:
- Social and community posts need the Preview yes and Post (ADR-163, ADR-165).
- Offer, week-plan and sales-loop emails always ask with the full text.
- Outreach campaigns send only after Steady reviews the prepared messages and presses
  approve.

## Decision
- The reminder's email is built first. The approval shows the address, the subject and
  every word.
- It is `always_ask`: no autonomy level and no Launch sends it without his yes.

## Consequences
- Every email Jackson can send now asks with its exact words first.
