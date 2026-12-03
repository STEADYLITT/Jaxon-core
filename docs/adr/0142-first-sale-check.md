# ADR-142: First-sale self-check

Date: 2026-12-04. Status: accepted.

## Context
The "Do this next" box (ADR-140) shows one step at a time. Steady also wants a single
screen that lists every blocker to the first real sale, in order. Each blocker should show
whether it is done, read from real data, so he can see how far away the sale is.

## Decision
- `GET /app/next` already returns every step in order. Each step now also carries:
  - a short `label` (for example "Whop webhook secret set");
  - a `note` that is shown once the step is done (for example "Whop (Jackson's guess)").
- **Two new steps join the road:**
  1. **Claude connected.** This is LIVE only when ANTHROPIC_API_KEY is set. Without it every
     draft is a marked MOCK and must not be posted, so it comes first after Global Stop.
  2. **STU's way to get paid is set.** This uses the ADR-141 Payments setting and comes
     before the checkout step. If STU is set to Shopify, the checkout step says to publish
     the Shopify product instead of creating a Whop plan.
- **Full order:**
  1. Global Stop off;
  2. Claude;
  3. Whop webhook secret;
  4. Whop test event;
  5. how STU gets paid;
  6. the real checkout link in the drafts;
  7. drafts written;
  8. the post channel (Upload-Post + Facebook);
  9. Steady's approval ("Post now");
  10. the sale.

  Track B's Shopify approval, publish, post and sale follow.
- **Console:** More starts with **First real sale: what's left** (anchor `#more/ready44`).
  - One row per step, each with:
    - ✓ or ✗;
    - who it is for (YOU / JACKSON / WAIT);
    - its track;
    - the plain-words instruction;
    - a Go link to the place to fix it.
  - The step "Do this next" points at is highlighted.
  - The list is re-read every time More opens.
  - Home's next-action box has an **Every step** link to it.
- Anchored sections now scroll below the sticky header (`scroll-margin-top`).

## Consequences
- Nothing new is stored. Every state is read live from settings, Whop webhook receipts,
  Payments, posts and verified sales.
- Where Claude isn't connected, "Do this next" now names the Claude key first.
