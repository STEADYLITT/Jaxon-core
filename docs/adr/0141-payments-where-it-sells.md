# ADR-141: Payments, and where each business sells

Date: 2026-12-04. Status: accepted.

## Context
Getting paid had no single answer anywhere in the product. STU sells on Whop. The Reality
Test business has a Shopify product, but it stays a draft until Steady publishes it. Stripe
was never built. Each post draft's checkout link came from code that assumed one provider
per track. Steady could not see or change where a business takes the money.

## Decision
- `businesses.sells_on` (migration 0037) can be `whop`, `shopify`, `stripe` or NULL. Only
  the owner sets it, with `PUT /companies/{id}/sells-on`, and the change is audited. Picking
  `stripe` is refused with "Stripe isn't built".
- If the setting is NULL, Jackson infers a default and labels it "Jackson's guess":
  - STU sells on Whop;
  - the Reality Test business sells on Shopify;
  - any other business has no default ("not set").
- `payments.checkout_for` decides the link that drafts carry:
  - A link Steady typed himself always wins.
  - Whop: the purchase link of the business's visible Whop plan, read from the Whop API.
  - Shopify: the product's store link, but only once the product is published (ACTIVE) and
    real (not MOCK). Until then it is the PLACEHOLDER, with the reason "still a DRAFT".
  - Stripe, or no setting: the PLACEHOLDER, with the reason in plain words.
- **When the setting changes**, the business's unposted drafts swap the old link for the new
  one, or for the PLACEHOLDER when there is no new link. This means a draft never points at
  the wrong place to pay. Each edited draft is reviewed again. A failed Whop read for the
  same provider never strips a good link.
- **When a Shopify product is published**, the drafts of a Shopify-selling business get the
  product link automatically.
- If STU is set to anything other than Whop, the Whop Re-check says so and changes nothing.
- `GET /app/payments` makes no outside calls. It lists the three providers from real
  configuration:
  - Whop: LIVE or MOCK;
  - Shopify: LIVE once a real product is published, DRAFT ONLY, or MOCK;
  - Stripe: NOT BUILT.

  It also lists each company with its setting, the link its drafts carry, or why there is no
  link.
- Console: More → Connections has a **Payments** block (anchor `#more/pay-h`). It shows the
  three provider rows and a "Sells on" picker for each company.

## Consequences
- Nothing is posted, sent or charged. Changing the setting only edits drafts, and edited
  drafts must be approved again.
- Adding Stripe later means adding one provider to `checkout_for` and making it pickable.
