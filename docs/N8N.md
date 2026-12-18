# n8n: turn on Jackson's hands (ADR-239)

n8n watches apps Jackson has no connector for and posts what it sees to Jackson. Jackson
installs its own workflows into n8n switched off; you turn each one on. Nothing n8n does
texts, emails or pays anyone.

## What it costs (ESTIMATE, checked Dec 15, 2026)

- **Self-hosted on Railway (recommended):** n8n used about 555 MB of memory idle in a test
  run (n8n 2.50.12). Railway charges $10 per GB of memory a month, $20 per vCPU a month and
  $0.15 per GB of volume a month (docs.railway.com/pricing/plans). That is about **$6 to $8
  a month** on top of Jackson's usage, on the same Hobby plan. It is usage-based, so it can
  be higher if n8n is busy.
- **n8n Cloud instead:** Starter is €20 a month billed yearly (2,500 runs a month), Pro €50
  a month billed yearly (n8n.io/pricing). No setup, but more than self-hosting.

## Go live, step by step

1. **Make the n8n service.** In Railway, open the Jackson project > **+ Create** > **Docker
   Image** > `n8nio/n8n:2.50.12` (the version Jackson was tested with). Give it a
   **volume** mounted at `/home/node/.n8n` and a public domain (Settings > Networking >
   Generate Domain).
2. **Set its variables** (the n8n service, not Jackson):
   - `N8N_ENCRYPTION_KEY` = a long random value. Keep a copy somewhere safe: without it
     n8n can't read its saved logins after a rebuild.
   - `WEBHOOK_URL` = `https://<the n8n domain>/`
   - `N8N_PROTOCOL` = `https`, `N8N_PORT` = `5678`, `GENERIC_TIMEZONE` = `America/New_York`
   - If n8n can't write to its volume on first start, add `RAILWAY_RUN_UID` = `0`.
3. **Open n8n** at its domain, create your owner login, then **Settings > n8n API > Create
   API key** with these scopes: workflow:list, workflow:read, workflow:create,
   workflow:activate, workflow:deactivate, credential:create.
4. **Tell Jackson** (Jackson service variables in Railway):
   - `N8N_BASE_URL` = `https://<the n8n domain>` (nothing after it)
   - `N8N_API_KEY` = the key from step 3
   - `JACKSON_N8N_KEY` = another long random value you make (24+ characters)
5. **Test.** Jackson > More > Connections > **Automations (n8n)** > Test. Then
   `POST /tenants/{t}/n8n/test` (the Test on the n8n page) should say "key OK".
6. **Install, in this order** (each goes in switched off):
   1. `ops-errors-to-jackson` first, so every later workflow reports its failures.
   2. `bidyard-contractor-apply`: no account needed. Turn it on; the form's address is in
      n8n (open the workflow, the first step shows the production form URL).
   3. `stu-new-student`: no account needed. Turn it on and give its production address to
      the landing page or quiz that collects sign-ups.
   4. `re-meta-lead-ads`: open it in n8n, connect your Facebook account, pick the page and
      lead form, then turn it on in Jackson. n8n refuses to turn it on until that's done.
   5. `re-sheet-new-rows`: connect Google, pick the sheet and tab, then turn it on.
   6. `ops-gmail-to-ticket`: connect the Gmail inbox, then turn it on. Install it with
      `business` set to the business that inbox belongs to.
   7. Make It cold email replies (ADR-244, ADR-245). Install one of these, not both:
      - `sales-instantly-poll`, for Instantly's Growth plan ($47/mo, no webhooks): in
        Instantly, Settings > Integrations > API keys, make a key with the emails:read
        scope. In n8n, Credentials > Add > Header Auth, name it Instantly, Name
        `Authorization`, Value `Bearer ` and then the key. Open the workflow, pick that login
        on "Read Instantly replies", then turn it on. It reads new replies every 15 minutes.
      - `sales-instantly-replies`, for Hypergrowth and up (webhooks): no account needed in
        n8n. Turn it on, copy its production address, and in Instantly add it as a webhook
        (Settings > Webhooks) for replies, unsubscribes, interested / not interested,
        meeting booked, out of office, wrong person, auto replies and bounces.
      Either way, replies land in the CRM; STOP, "not interested" and bounces are opted
      out; interested leads and questions get a reply drafted in Preview. You answer from
      Instantly's inbox.
   8. `marketing-weekly` (ADR-247): no account needed. Every Monday at 8 AM it tells
      Jackson a new week started. Jackson drafts the week into Preview only if the Marketing
      Lead is switched on in Home > Marketing team, and only the pieces whose agents are on.
      With the Lead off it does nothing. Turn it on last, after you've looked at a sample
      week (the "Draft a sample week" button).
   9. `sales-run` (ADR-248): no account needed. Every weekday at 9 AM (New York time) it
      tells Jackson a new sales day started. Jackson runs the Sales team only if the Sales
      Manager is switched on in Home > Sales team, and then only the workers that are on
      (lead list, booking follow-ups, call briefs, payment-link emails: all drafts in
      Preview). With the Sales Manager off it does nothing. Turn it on last, after you've
      pressed "Run once now" and looked at the drafts.
   10. `research-run` (ADR-249): no account needed. Every Monday at 7 AM it tells Jackson a
      new research week started. Jackson scores the open ideas and saves a top-three ideas
      report only if the Research Lead is switched on in Home > Research team, and only the
      pieces whose agents are on. With the Lead off it does nothing. It never scrapes: the
      "Weekly trend pull" switch (off by default) only files one capped Google Trends
      request that waits for your OK. Turn it on after you've read a report from the "Run
      research once now" button.
   11. `offers-run` (ADR-250): no account needed. Every Monday at 9 AM it asks Jackson to
      check the offers. Jackson reads the live offers (pages and checkouts) and drafts
      offer sheets, page drafts and checkout plans into Preview, held, only if the Offer
      Lead is switched on in Home > Offers team, and only the pieces whose agents are on.
      With the Lead off it does nothing. Nothing goes public and no product or payment link
      is made. Turn it on last, after you've looked at one run (the "Run once now" button).
   12. `delivery-run` (ADR-251): no account needed. Every 30 minutes it tells Jackson to
      check delivery. Jackson acts only if the Delivery Lead is switched on in Home >
      Delivery team, and then only the agents that are on: welcome email drafts, access
      plans (held), Make It build briefs (held), support answer drafts and site update
      drafts, all in Preview. With the Lead off it does nothing. Nothing is sent, granted
      or charged. Turn it on last, after you've pressed "Run once now" and looked.
   13. `retention-run` (ADR-252): no account needed. Every day at 9 AM it tells Jackson a
      new day started. Jackson runs the Retention team only if the Retention Lead is
      switched on in Home > Retention team, and only the agents that are on: check-in,
      review-ask and win-back email drafts into Preview, upsell picks onto Sales' CRM list,
      and the churn list. With the Lead off it does nothing. Nothing is sent: you send the
      emails yourself. Turn it on last, after you've pressed "Run once now" and looked.
   14. `data-run` (ADR-253): no account needed. Every morning at 7 AM it tells Jackson a
      new day started. Jackson counts the money, the funnel and the ad numbers already
      reported, checks the alarms and saves the morning report, only if the Data Analyst is
      switched on in Home > Data team, and only the pieces whose agents are on. With the
      Data Analyst off it does nothing. An alarm shows in Jackson's alerts; nobody is texted
      or emailed. Try "Run the numbers now" on the card first.
7. **Watch the log.** The n8n page in Jackson lists the last 15 calls with the reason for
   any refusal.

## What it will not do

- Message anyone. Seller leads get follow-up drafts in Preview; you send them.
- Run when the key is wrong or missing: every call is refused and logged.
- Let anyone but the owner install or turn on a workflow.
- Bulk-import workflows from GitHub collections. They are ideas only.
