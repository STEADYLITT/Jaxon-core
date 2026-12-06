# ADR-171: publish approvals say what goes live

## Context
Three approvals for public changes named only an id:
- "publish shopify product 1234";
- "publish course 'X' (student platform + sales page)";
- "launch site <uuid> version 3 on domain".
From those, Steady couldn't tell which product, at what price, or with which checkout
link he was putting live.

## Decision
- **Shopify:** the approval names the product, its price, its handle and id, and says it
  becomes visible and buyable in the store.
- **Course:** the approval names the course and shows its price, the Whop checkout link
  (or "none yet: the sales page shows no buy button") and the pages that go live.
- **Site:** the approval shows the full https address and the pages going live.
- Scope is unchanged. These are still `production_change`: they ask every time, unless a
  Launch Steady approved ticks that channel.

## Tests
test_shop, test_hosting: each approval's wording is checked.
