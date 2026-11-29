# ADR-079: The Whop sales loop

## Context
Steady wants every verified Whop payment or new membership to:
- show up in the City and the console within seconds;
- update revenue;
- start the CFO and CRO agents (a receipt check, a thank-you draft and onboarding), with the drafts waiting for his approval.

Until `WHOP_WEBHOOK_SECRET` is set, it must show MOCK and name the variable.

## Decision
- **Connections** has a "Whop sales loop (webhook)" row that needs `WHOP_WEBHOOK_SECRET`. It is MOCK, with the variable named, until the secret is set. Its webhook URL is shown ready to copy. While the secret is unset, the webhook refuses calls (503) and names the variable.
- **A verified `payment.succeeded`** (Standard Webhooks signature, replays refused):
  - It is recorded once as revenue (unchanged, idempotent on the Whop payment id).
  - It immediately emits `revenue.recorded` with source `whop`. The City lights the gold beam and the ticker reads "Revenue $49.00 (Whop)". The console activity shows the same line.
  - It starts three small runs, idempotent on the payment id, so the two drafts wait side by side:
    1. **CFO · Payment Matcher (`receipt_check`):** the sale must be recorded exactly once, with exactly the amount Whop reported. Anything else raises the weird-payment interrupt. Nothing is corrected by hand.
    2. **CRO · Success Manager (`sale_thanks`):** a thank-you email built only from the real payment (name, product, amount).
    3. **CRO · Onboarding (`sale_onboard`):** a welcome / how-to-get-access email.
- **A new `membership.activated`** emits `member.joined` and starts the onboarding draft.
- **Both emails are drafts.** Each one asks Steady with the full text in the approval. After his yes it is sent only if email is LIVE and Whop gave an address; otherwise the task records why nothing was sent.
- The three task kinds are those agents in the company catalog and on their City floors.

## Consequences
- Screenshots: `docs/city-shots/25-whop-loop/`.
