# ADR-248: the Sales team (the Sales leg), every agent switched off

## Context
Steady asked for all seven of Jackson's legs to be built with every agent in place, each leg
switched off, each with a card on Home so he can watch it (Dec 17-18, 2026). The Sales leg
in the org chart is a Sales Manager and nine workers: Lead List Builder, Lead Cleaner, Cold
Emailer, Reply Sorter, Reply Writer, Call Booker, Call Prep, Checkout Sender, Callback Caller.

Much of it already existed on main and is not changed here:
- the Make It Command 3-email sequence drafts (`make_it_sales.ensure_drafts`, ADR-244);
- the reply sorter and reply drafts (`make_it_sales.handle_reply`), fed by the n8n workflows
  `sales-instantly-poll` / `sales-instantly-replies` as event `sales.reply` (ADR-244/245);
- the booking link and mailing address Steady types once (`booking`, ADR-184/185);
- the consult questions (`consult_kit`, ADR-178) and the checkout link per business
  (`payments.checkout_for`, ADR-141);
- contacts, consent and permanent opt-outs (`crm`, `Contact`, `Suppression`, ADR-028).

Instantly, GoHighLevel and Retell are not connected to Jackson.

## Decision
`sales_team.py` is a coordinating layer over that code, in the Marketing team's pattern
(ADR-247): ten agents, each with a plain job, its keys (names only, shown as set or
missing) and what's missing; a switch per agent in MemoryRecord `sales_team:switch:<agent>`,
all OFF by default; a board for the Home card.

| Agent | Built over | Can be switched on |
|---|---|---|
| Sales Manager | CRM stages, filed replies, Preview counts | yes |
| Lead List Builder | CRM contacts at stage new | yes |
| Lead Cleaner | Suppression hashes, `crm.norm_email`, company names | yes |
| Cold Emailer | `make_it_sales.ensure_drafts` | no: needs Instantly |
| Reply Sorter | `make_it_sales.handle_reply` via n8n | no: it runs with its n8n workflow |
| Reply Writer | `make_it_sales.handle_reply` reply drafts | no: it runs with its n8n workflow |
| Call Booker | replies filed in the CRM + `booking` | yes (GoHighLevel parts missing) |
| Call Prep | CRM contact + `consult_kit.QUESTIONS` | yes |
| Checkout Sender | `payments.checkout_for` (saved links only) | yes |
| Callback Caller | nothing: no calls from Jackson | no: needs Retell and written consent |

What each piece makes:
- Lead List Builder: one held lead-list draft (CSV) of up to 30 clean new leads not on an
  earlier list, optionally by business type and town. 30 is Instantly's slow-ramp figure per
  warmed inbox (S_INSTANTLY). Opt-outs and bad emails are always left out.
- Lead Cleaner: counts of new leads that are opted out, have a bad email or repeat a company.
  It never deletes or changes a contact.
- Call Booker: one booking follow-up email draft per lead who said interested or asked a
  question 2+ days ago and is still at "replied".
- Call Prep: one held call brief per lead at "meeting". It does not read their website.
- Checkout Sender: one payment-link email draft per lead at "proposal", only if Jackson has a
  saved checkout link for Steady Ventures; otherwise it says why. It never marks a deal won.
- Sales Manager: the pipeline from the CRM, and a "pause the campaign" suggestion when at
  least 10 replies are in and half or more are STOP / not interested (Jackson's rule).

Email drafts carry `{postal_address}` (or the saved address) and the opt-out line. They are
email ContentItems, which the content routes refuse to post (`email_is_yours`). Lead lists
and briefs are held, so they can't be approved.

Routes: `GET /tenants/{id}/app/sales/leg`, `POST .../leg/switch/{agent}` (owner only; 422 for
an unknown agent or one that can't be switched on), `POST .../leg/run` ("Run once now": every
piece once, whatever the switches say). n8n: event `sales.run` and template `sales-run`
(weekdays 9 AM New York time, `reaches_people: false`). The run does nothing unless the
Sales Manager is on, and then only the workers that are on.

## What's off
Every switch. Nothing is emailed, called, texted, charged or posted from Jackson. The
`sales-run` workflow installs switched off like every template.

## What's missing
- Instantly connected to Jackson (`INSTANTLY_API_KEY` is the name the board checks; nothing
  reads it yet). Today Steady loads drafts and lead lists into Instantly himself.
- GoHighLevel (`GHL_API_KEY`) for the calendar, reminders and no-show follow-ups.
- Retell (`RETELL_API_KEY`) and Twilio for the Callback Caller, plus written call consent per
  person (`Contact.call_consent_at`). It stays off.
- Reading a lead's website for Call Prep (Apify costs per run; not wired).
- A checkout link for Steady Ventures (More > Payments) before the Checkout Sender drafts
  anything.
