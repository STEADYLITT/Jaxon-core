# ADR-251: The Delivery team (the Delivery leg), switched off

## Context
Steady (Dec 17-18): build all seven of Jackson's legs, every sub-agent in place and every
leg switched off, each with a card on Home so he can watch it, then turn them on one at a
time. The org chart's Delivery leg: a Delivery Lead (AI) and five workers: Welcome Sender,
Access Granter, Project Intake, Support Agent, Status Updater. Trigger: a paid order (the
Whop payment webhook). For Make It Command, Delivery only takes in the job and keeps the
client updated; the build is still done by Steady, Q or Claude Code.

Most of the machinery already exists, so this ADR adds a coordinating layer, not new
senders: Whop payments and memberships as Whop reported them (ADR-041, ADR-098), the Whop
sales loop that drafts a welcome email for a fresh sale and asks Steady before it goes
(ADR-079), the Discord/Telegram access sync (ADR-044), support tickets (ADR-068), the CRM,
the website factory and Netlify, Preview (ADR-161) and n8n (ADR-239).

## Decision
- `delivery_team.py`: the six agents, each with its job, AI or automation, the env var names
  it would use (the board shows set / missing, never a value) and what it does by itself
  when switched on. Switches: MemoryRecord `delivery_team:switch:<agent>`, OFF with no row.
  Only the owner switches (`POST /tenants/{t}/app/delivery/leg/switch/{agent}`).
- Delivery Lead `orders()`: every paid Whop order (revenue rows, source whop) Jackson learned
  of in the last 30 days, matched to its Whop membership through the purchase history. A
  sale a sync backfilled (paid more than 30 days ago) is not a new order. For each: the
  welcome (the sales loop's run, or a Delivery draft) and the access (Whop membership
  status; Discord role if Discord is connected). Not onboarded an hour after it was paid ->
  flagged on the board. Read-only. Buyer names only for the owner (ADR-098).
- Welcome Sender: a welcome email draft in Preview for an order with no welcome at all (the
  sales loop starts one only for a sale Jackson heard of within 48 hours). Steady Trades
  University welcomes use Steady's own pitch and carry the risk line; Make It Command asks
  the client for their intake. Postal address placeholder and opt-out in every email.
- Access Granter: an access plan (held) for an order whose access Jackson can't confirm.
  Granting access in Whop is a change to Steady's account, so the leg never does it.
- Project Intake: a build brief (held) for each Make It client marked Won in the CRM (contact
  of Steady Ventures), from the contact's notes (their words), with the open questions and a
  website-factory requirements skeleton. It opens no GitHub issue.
- Support Agent: an answer draft for an open ticket that the Whop access words (ADR-079),
  Steady's SU pitch and features, the Replay Trainer facts, Make It's written-scope promise
  or the business's offer notes cover. Refunds, cancels, disputes, angry or upset customers
  and trading-advice questions are listed for Steady, never drafted. Tickets stay open.
- Status Updater: an update email draft when a Make It client's site (matched by contact
  email or business name) is built (passed its checks) or live (a real https link only,
  never a MOCK address). One draft per site per step.
- Every email is an email ContentItem: Jackson never sends or posts it (the content route
  refuses email). Held drafts can't be approved as posts.
- `POST /tenants/{t}/app/delivery/leg/run`: every agent once, on Steady's press ("Run once
  now"). n8n template `delivery-run` (every 30 minutes, `reaches_people: false`) -> event
  `delivery.run` -> `delivery_team.run()`: nothing unless the Lead is on, then only the
  agents that are on.
- `GET /tenants/{t}/app/delivery/leg` and the console card "Delivery team" on Home: agents
  with switch, keys and needs, orders, flags, tickets for Steady, drafts waiting. Text only.

## What's off / what it will not do
- Every switch ships OFF. Nothing is sent, posted, granted, charged or opened (no GitHub
  issue, no Whop change, no Discord role) by the leg.
- A key's value is never shown: only whether it is set.

## What's missing
- Whop doesn't give Jackson the buyer's email outside the webhook, so welcome drafts leave
  it for Steady to copy from Whop.
- There is no Make It intake form yet: the intake is the client's CRM notes (n8n's
  `contact.new` can file a form's answers there).
- The n8n workflow `delivery-run` has to be installed and turned on.
