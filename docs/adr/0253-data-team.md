# ADR-253: The Data team (the Data leg), switched off

## Context
Steady (Dec 17): build all seven of Jackson's legs, each with its sub-agents, every one
switched off, with a card on Home so he can watch it, then turn them on one at a time. The
org chart's Data leg: "Data tells Jackson what is making money": a Data Analyst (AI) and
five workers: Revenue Tracker, Ad Spend Tracker, Funnel Tracker, Alarm, Daily Report Writer.
It runs every morning; the org chart gives it no start or pause.

Most of the numbers are already in Jackson's Postgres, so this ADR adds a reading layer, not
new syncs:
- sales and refunds: `revenue_entries` (Whop sync and webhook, Shopify orders, paid
  invoices, Steady's own entries, imports). Estimates are their own kind (ADR-029).
- ad numbers: `ad_campaigns.spend_cents_reported / results / clicks / impressions`, as Meta
  or TikTok last reported them for Jackson's own ad drafts (ADR-048, ADR-125). Lifetime
  totals, not per day.
- the funnel: Jackson's own sent emails (`outreach_messages`), cold-email replies filed from
  Instantly through n8n (`sales.reply` events, ADR-244/245), CRM stages (`contacts.stage`).
- complaints: spam complaints (`suppressions.reason = 'complaint'`, Resend webhook) and
  angry support tickets (`tickets.mood = 'angry'`).
- alerts: `alert.raised` events (the City inbox and the Home activity feed; cost guard and
  watchdog use them too).

Missing: Meta Ads and TikTok Ads keys (no daily spend per ad), Instantly (its own sends are
not seen) and GoHighLevel (calendar bookings are not seen).

## Decision
- `data_team.py`: the six agents, each with its job, AI or automation, the env var names it
  would use (the board shows set / missing, never a value) and what it does by itself.
  - Revenue Tracker `revenue()`: sales, refunds and net for the last 24 hours and 7 days,
    per business; what a payment provider reported (Whop, Shopify, Stripe) apart from what
    was typed in, invoiced or imported. Estimates and non-USD rows are never added in.
  - Ad Spend Tracker `ad_spend()`: reported spend and results to date. It can't be switched
    on: pulling daily spend needs the Meta / TikTok keys. The reported numbers are still
    shown and go in the report, labelled "as Meta/TikTok last reported".
  - Funnel Tracker `funnel()`: emails Jackson sent, cold-email replies by kind, "booked a
    call" replies (7 days), contacts at meeting and won now; names what it can't see.
  - Alarm `alarms()` + `record_alarms()`: three rules in constants at the top of the file.
    Sales drop: under half of the daily average of the 7 days before (only when that
    average is 1+ a day). Spend spike: spend added since the last report $20+ and more
    than double what the report before added (two reported totals; no guess). Complaints
    rise: at least one in 24 hours and above twice the 7-day daily average. Each fired
    alarm is one `alert.raised` event a day (payload kind `data_alarm`). Nobody is texted,
    emailed or called.
  - Daily Report Writer `report_text()` + `save_report()`: the morning numbers in plain
    words, saved as MemoryRecord `data_team:report:<YYYY-MM-DD>` (the numbers the next
    report compares against in `source_detail`). Written by code, no model call. Again the
    same day replaces it (the old one is kept as superseded).
  - Data Analyst `checks()`: do the numbers add up (refunds over sales, sales with no
    business, estimates kept out, other currencies, clicks over views) and what changed
    since the last report.
- Switches: MemoryRecord `data_team:switch:<agent>`, OFF with no row. Only the owner
  switches (`POST /tenants/{t}/app/data/leg/switch/{agent}`); unknown agents and the Ad
  Spend Tracker answer 422.
- `POST /tenants/{t}/app/data/leg/run` ("Run the numbers now"): every piece once, on
  Steady's press, whatever the switches say.
- n8n template `data-run` (every morning 7 AM, `reaches_people: false`) -> event
  `data.run` -> `data_team.morning()`: nothing unless the Data Analyst is on, then only the
  pieces whose agents are on.
- `GET /tenants/{t}/app/data/leg` and the Home card "Data team": the money bar (real rows
  only, "no data yet" when empty), the funnel, today's alarms, the last report, and the
  agents with their switches. Text only.
- Routes live in `routes_analytics.py` (already registered), so `main.py` is unchanged.

## What it will not do
- Text, email, call or post anything; spend or charge anything; sign up for anything.
- Estimate or invent a number. Empty tables say "no data yet".
- Read out a key's value: only whether it is set.

## What's off and what's missing
- Every agent is off. The Ad Spend Tracker can't be switched on until Meta / TikTok keys
  exist and a per-day pull is built.
- Instantly and GoHighLevel aren't connected, so the funnel misses Instantly's own sends
  and calendar bookings.
- "Money in minus ad spend" isn't shown per day: Meta / TikTok report lifetime totals, so
  only "spend added since the last report" is real until daily pulls exist.
