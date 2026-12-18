# ADR-252: The Retention team (the Retention leg), switched off

## Context
Steady (Dec 17-18): build all seven of Jackson's legs, each with its sub-agents, every agent
switched off, each with a card on Home so he can watch it, then turn them on one at a time.
The Retention leg in the org chart: a Retention Lead (AI) and six workers: Follow-up Sender,
Churn Watcher, Upsell Picker, Review and Referral Asker, Win-back Writer, Community Helper.

What already exists and this leg builds over (no new senders): Whop memberships with the
purchase history Whop reported (whop_sync, ADR-041/098/229), Whop refunds as RevenueEntry
rows, the signed Whop webhook log (WebhookReceipt, ADR-099), the CRM (Contact), Preview
drafts with the exact-words yes (ContentItem, ADR-161; email drafts can't be sent from
Jackson, 409 email_is_yours), the sales loop's thank-you and welcome drafts (ADR-079) and
the Discord/Telegram community bots (ADR-044, ADR-064). Whop does not give Jackson
members' email addresses (ADR-080).

## Decision
- `retention_team.py`: the seven agents, each with its job, AI or automation, the env var
  names it would use (the board shows set / missing, never a value) and what it does by
  itself when switched on. Switches: MemoryRecord `retention_team:switch:<agent>`, OFF with
  no row. Only the owner switches (`POST /tenants/{t}/app/retention/leg/switch/{agent}`).
- Follow-up Sender: check-in email drafts on day 3, 7 and 30 after a member's FIRST Whop
  purchase date as Whop reported it (never the day Jackson first saw the row, so the
  3,000-member backfill can't flood Preview), up to 3 days late. One draft per business per
  milestone per day, listing who it's for; each member gets each check-in once.
- Churn Watcher (read-only): failed payments (Whop status past_due / unresolved, and
  payment.failed webhook calls in the last 7 days), cancels and expiries whose period ended
  in the last 30 days, refunds this week, open refund requests. Changes nothing.
- Upsell Picker: plain rules over real rows. Steady Trades University members with access,
  first purchase 14+ days ago and no coaching purchase -> one-on-one coaching. Won Make It
  Command clients (Steady Ventures contacts at stage won) with no hosting noted -> monthly
  hosting. Each pick goes on Sales' list in the CRM: an existing-customer contact (lawful
  basis existing relationship) with a "[Retention team] upsell ready" note. A contact's
  stage is never changed. No outreach, no prices.
- Review and Referral Asker: an email draft for members with access who paid 2+ times and
  were never refunded, and won Make It clients with no upset ticket or refund request. It
  asks for a review in their own words and says it's shared only with their yes, exactly as
  written; plus "forward this" for a referral. No reward is offered and no testimonial is
  ever written for anyone (FTC reviews rule). Each person is asked once.
- Win-back Writer: one personal note draft per member whose membership ended in the last 60
  days, with their first name and product as Whop sent them. Improve in Preview has Claude
  rewrite it.
- Community Helper: a held Discord welcome draft (once) and a held welcome for new members
  with a linked Discord (their ids from Whop). Held drafts can't be approved as posts.
- Every email draft has a {postal_address} placeholder and "Reply STOP" (CAN-SPAM).
  Steady Trades University drafts carry the house risk line. No prices, results or
  testimonials anywhere.
- Runs: `run_once()` (the "Run once now" button, owner only) runs every piece once. The
  daily n8n workflow `retention-run` (9 AM, event `retention.run`, reaches_people false)
  runs nothing unless the Retention Lead is on, then only the agents that are on.
- Console: `retentionteam.js` card on Home (text only): agents, switches, keys set/missing,
  drafts waiting, who is on Sales' list, the churn list when the Churn Watcher is on.

## What's off
Everything. Every switch ships OFF, and even on, nothing is sent, posted, charged or
called: emails are drafts Steady sends himself, Discord drafts are held, upsell picks are
CRM notes for Sales.

## What's missing
- A Discord bot key (DISCORD_BOT_TOKEN, DISCORD_GUILD_ID): the Community Helper can't read
  or answer the Discord, so it can't be switched on. Answering by itself isn't built.
- Members' email addresses: Whop doesn't give them to Jackson, so the drafts list who
  they're for by name / Whop username; Steady sends from his own list.
- Steady's mailing address for {postal_address}.
- Make It clients' start dates: the CRM has no won date, so they get no day 3/7/30
  check-ins yet; only the review ask and the hosting pick.
- The n8n workflow `retention-run` installed (docs/N8N.md step 8).
