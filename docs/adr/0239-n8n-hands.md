# ADR-239: n8n is Jackson's hands

## Context
Steady asked for n8n workflows "built into Jackson so we can actually start using Jackson to
run companies and make money", "like the first plan". The first plan (JAXON OS chat
"Building agents for Jackson") was: n8n workflows are JSON and n8n has an API, so Jackson
takes a request, writes the workflow JSON, pushes it to n8n switched off, and Steady
reviews and turns it on. Build two or three by hand first as templates, then let Jackson
create from templates, and only later from scratch.

Jackson already has its own job queue, approvals, connectors and webhooks. What it lacks is
a cheap way to watch apps it has no connector for: Facebook/Instagram lead forms, Google
Sheets, Gmail, simple hosted forms. n8n has hundreds of those.

## Decision
- n8n runs as a second service next to Jackson (same Railway project). It is the hands,
  Jackson is the brain: n8n only watches apps and posts what it sees to Jackson. Jackson
  stays the only approval gate and the only thing that messages a person.
- Templates live in `services/api/jackson_api/n8n_templates/` (one JSON per workflow:
  `meta` + `workflow`). None sends to a person (`reaches_people: false`, checked by a test
  that also bans email/SMS/Slack nodes). First six:
  - `re-meta-lead-ads`: Facebook/Instagram lead form -> `seller.lead` -> Lead Hub + follow-up
    drafts in Preview (the existing seller-form path, now saying which form it came from).
  - `re-sheet-new-rows`: new Google Sheet rows -> `property.list` -> Lead Hub import (merge by
    address; list type `export` by default).
  - `ops-gmail-to-ticket`: new Gmail -> `ticket.new` -> a Signal ticket for a business.
  - `stu-new-student`: a private web address a landing page posts sign-ups to ->
    `contact.new` -> CRM under Steady Trades University.
  - `bidyard-contractor-apply`: a hosted n8n form (company, trade, counties, licensed /
    insured / workers' comp / LLC yes-no, contact consent; no tax ids, no uploads) ->
    `contact.new` -> CRM under BIDYARD (new seeded business).
  - `ops-errors-to-jackson`: any Jackson workflow that fails -> `n8n.error` -> the City.
- `POST /hooks/n8n/{tenant}` takes `{type, data, source, event_id}` with header
  `X-Jackson-Key` = `JACKSON_N8N_KEY` (constant-time compare). Every call is logged in
  `webhook_receipts` with source `n8n` (ADR-099), never the body or the key. 500 events a
  tenant a day, then refused and logged. Unknown types and businesses are refused with a
  plain reason. Consent is recorded only when the form said yes; otherwise the CRM basis is
  `legitimate_interest`. A seller lead's text is not queued from here.
- Owner only: `POST /tenants/{t}/n8n/install` fills a template (hook address, the
  `Jackson` header credential it makes once in n8n, business, list type) and creates it in
  n8n switched off; `/n8n/switch` turns it on or off; `/n8n/test` runs a `jackson.test`
  event. Installing the errors template first makes it every later workflow's error
  workflow. `GET /tenants/{t}/n8n` shows the catalog, what is installed and on, and the last
  15 calls. New connector `n8n` (N8N_BASE_URL, N8N_API_KEY, JACKSON_N8N_KEY) with a
  read-only Test.
- License: n8n's Sustainable Use License allows internal business use and building
  workflows for clients; it does not allow letting outside users build their own workflows
  in it or white-labelling it. So n8n stays behind Jackson for Steady's own companies; it is
  never offered to customers as an automation builder.
- Free collections (Zie619/n8n-workflows, MIT; enescingoz/awesome-n8n-templates,
  CC-BY-4.0) are ideas only, never bulk-imported: a scan on Dec 15 found 7 files in the first
  with key-like strings.

## Consequences
- Turning on a workflow is one press after its app account is connected inside n8n.
- n8n adds a monthly cost (see docs/N8N.md) and one more service to keep up to date.
- Next: Jackson writes new templates from a request (the first plan's later step), still
  installed switched off.
