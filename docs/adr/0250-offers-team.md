# ADR-250: The Offers team (the Offers leg), switched off

## Context
Steady (Dec 17): build all seven of Jackson's legs with every agent in place, each leg
switched off, then turn them on one at a time, with a card on Home to watch each one. The
org chart's Offers leg: an Offer Lead (AI) and three workers: Offer Writer (AI), Page
Builder (Netlify) and Checkout Builder (Whop, Shopify). Offers is on demand, not daily: it
serves the three live offers (Make It Command, Steady Trades University, the Replay
Trainer); new offers wait until one of these sells steadily. Make It's site keeps "Book a
call" and shows no prices (Steady, Dec 16).

The machinery already exists, so this ADR adds a coordinating layer, not new publishers:
the website factory (`sites.build_site` and `static_checks`, ADR-027) with Netlify
publishing only after an owner-approved launch (ADR-045), Whop checkout links (ADR-041),
Shopify drafts that go live only through an approval (ADR-025), Preview's held drafts
(ADR-161) and the copy checks (`connectors.claims`, `house_rules`).

What approve does today: `governance.decide_approval` re-queues the waiting task, which
then does its action (deploy a site version, publish a Shopify product). Linking a Whop
plan to a course (`POST /whop/links`) asks Whop for a checkout link when a person presses it
in Jackson; no agent does it.

## Decision
- `offers_team.py`: the three offers (facts and real links only, the same facts the
  Marketing team uses) and the four agents, each with its job, AI or automation, the env
  var names it would use (the board shows set / missing, never a value) and what it does
  by itself when switched on.
  - Offer Lead `live_offers()`: each offer's page, call to action and what Jackson knows of
    its checkout (Whop links with a checkout link, Shopify products by status, sites built
    in Jackson). Read-only.
  - Offer Writer `offer_sheet()`: who it's for, what they get, the call to action and the
    page words. Bonus, promise/refund terms and price are left blank for Steady.
  - Page Builder `page_draft()`: renders the offer page with the website factory and runs
    its checks (HTML, accessibility, no invented claims); the words, the page settings and
    the check result are kept. No site row, no build version, no deploy.
  - Checkout Builder `checkout_plan()`: for an offer that takes money and has no checkout
    link in Jackson, the steps to link a Whop plan (Steady's press) and a note that Shopify
    products stay drafts until he approves Publish. Make It Command gets none, by rule.
- Every draft is a Preview ContentItem (channel `blog`, `in_review`) with `review.held`, so
  Preview refuses to approve it and nothing can post it. Titles
  `Offers team <ISO week> · <offer> · offer sheet | page draft | checkout plan`, once a week.
  Trading drafts end with the risk line.
- Switches: MemoryRecord `offers_team:switch:<agent>`, OFF with no row. Only the owner
  switches (`POST /tenants/{t}/app/offers/leg/switch/{agent}`). All four can be switched
  on, because each only reads or drafts.
- `POST /tenants/{t}/app/offers/leg/run`: every piece once, on Steady's press ("Run once
  now"), whatever the switches say.
- n8n template `offers-run` (Monday 9 AM, `reaches_people: false`) -> event `offers.run`
  -> `offers_team.weekly()`: nothing unless the Offer Lead is on; with only the Lead on it
  reads the list and drafts nothing; otherwise only the pieces whose agents are on.
- `GET /tenants/{t}/app/offers/leg` and the console card "Offers team" on Home: agents,
  switches, keys, held drafts waiting, live offers with page and checkout. Text only.

## What's off / what it will not do
- Every switch ships off. Nothing is published, no product or payment link is created, no
  Approval or run is started and nothing is approved. Whop, Shopify and Netlify are never
  called from this module.
- No prices, bonuses, guarantees, results or income claims. No key value is ever shown.

## What's missing
- The n8n workflow `offers-run` installed and turned on (after one look at "Run once now").
- Whop checkout links for Steady Trades University and the Replay Trainer, if they are to
  be sold through Jackson: Steady picks the Whop plan and its price.
- NETLIFY_AUTH_TOKEN and a verified domain before any Jackson-built page can go live (and
  his approval at Launch every time).
