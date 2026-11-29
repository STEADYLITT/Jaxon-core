# ADR-080: Offer push for limited-time Whop codes (drafts only)

## Context
Steady wants a revenue push for the BLACKFRIDAY and REPLAY1 codes, which end on Dec 1. Jackson drafts but does not send. The offer plan uses only real Whop data (payments, codes, past buyers), and the drafts are queued in Approvals.

## Decision
- **Starting a push.** On Jackson's home, Steady enters the codes and the end time (prefilled BLACKFRIDAY, REPLAY1, 2026-12-01 23:59 UTC) and presses "Draft offer push". This calls `POST /offers/push` (owner only). Codes that have already ended are refused.
- **Facts.** `offer_push.facts` builds every number from real rows only:
  - Whop sales and revenue over 30 and 90 days, 90-day refunds, and the average sale (`RevenueEntry`, source `whop`);
  - past buyers, split into active and lapsed members (`WhopMember`).
- **Code usage is not read.** Jackson doesn't read Whop promo codes yet. The promo-code API couldn't be checked from this environment, so it isn't guessed. The plan says "not read" instead.
- **Drafts.** Three small runs (`offer_draft`, the CRO's Win-Back agent), idempotent per codes and end date, so the drafts wait side by side:
  - a comeback email for lapsed buyers;
  - a thank-you plus "gift for a friend" email for active members;
  - a community announcement (a public post).
  - Each one asks Steady with its full text, its real audience size and the plan (`always_ask`).
  - An empty audience drafts nothing and says why.
- **Approving sends nothing.** Steady's yes records the draft as approved. Whop doesn't give Jackson members' emails, so nothing is sent from here, and the task says so.

## Consequences
- Screenshots: `docs/city-shots/26-offer-push/`.
- **Next:** read Whop promo-code usage once the endpoint can be checked against Whop's docs.
