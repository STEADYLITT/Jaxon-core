# ADR-094: Shopify drafts ready to approve, from STU's real offers

## Context
Steady wants a batch of real product drafts waiting in Approvals so one yes creates them as
DRAFT products in Shopify, nothing live. Store builds made one draft per opportunity, and
each draft asked on its own.

## Decision
- `POST /shop/batch` (owner only) starts a `shopify_batch` task for STU (or a named
  business) with the `shopify.drafts` tool in scope.
- The task reads STU's real offers live from Whop: every product with a paid payment, at
  its real price (the most common paid total), with its number of paid sales. A product
  with no paid sale is never staged (Rule Zero).
- Claude writes each description when LIVE (ADR-090); the QA claim check runs on it, and a
  failing version falls back to a plain template.
- ONE approval (`sandbox_change`, always asks) lists every product, price and description.
  After the yes, each product is created through `ShopHandle.create_draft` with that same
  approved action (same task, same words), so the batch needs exactly one yes. Each
  product must come back as a verified DRAFT or the batch stops.
- Nothing is published or made active; publishing stays its own production change.

The console's Money page has "Stage Shopify drafts from Whop offers".

## Consequences
Reads Whop payments (up to 500 rows). One fast Claude call per product (at most 10).
