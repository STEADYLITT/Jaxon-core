# ADR-133: Track A's checkout is re-checked, never a stale error

## Context
After #114 every Whop list call sent `account_id`, and the Whop sync worked live (0
memberships, 0 payments: correct). But the Reality card's step "Real Whop checkout link in
the posts" still showed "Whop refused the product list: Use account_id instead of
company_id."

That was not a live call: it was the answer saved when the week of STU drafts was written
(on the #113 deploy, before the fix), and nothing ever asked Whop again.

## Decision
- **Re-check from Whop** (`refresh_checkout`) on every deploy and with a **Re-check Whop**
  button on the card. It reads products and plans with `account_id` and keeps the outcome
  with the time. The card shows this latest check, never the draft-time answer.
- **Found:** a real link (STU's visible plan, the cheapest paid one) is saved as STU's
  checkout and put into every unposted STU draft in place of the PLACEHOLDER. Each edited
  draft is reviewed again.
- **Steady's own link wins:** a link Steady sets himself is never overwritten by Whop's.
- **Not found:** the card says so in plain words:
  - no product: "No Whop product for Steady Trades University yet: create the product and a
    plan in Whop first, then press Re-check";
  - no plan: "No plan for Steady Trades University in Whop yet: create the plan in Whop
    first (visible, with a price), then press Re-check";
  - a timeout or Whop error: "Whop didn't answer…" or "Whop answered: …". A Whop problem
    never breaks a deploy.
- **Real $ out explained:** each track shows what it's made of, e.g. "$0.02 for Claude
  writing this track's drafts (live AI cost) + $0.00 spent on tools or ads (none yet)".
