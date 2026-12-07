# ADR-181: cold-email sequences for custom builds and the AI sales coach

## Context
Only the missed-call bundle had a cold-email sequence (ADR-162). The ad test plans
(ADR-175) cover all three offers. Email is the cheapest channel Steady already uses: he
loads drafts into Instantly himself.

## Decision
`offer_emails.py` holds two new 3-email sequences, one for custom builds and one for the
AI sales coach. They use the same shape as ADR-162: day 1, day 3 and day 8, in plain text.

Every email:
- starts from one real detail about the business;
- offers the free 15-minute consult through `{booking_link}`;
- shows a real build or a page labelled DEMO;
- carries `{postal_address}` and "Reply STOP and I won't email you again." (CAN-SPAM).

They never state prices, results or clients (FTC reviews rule). They go to business
addresses only, at about 30 a day per warmed inbox (Instantly).

`POST /app/marketing/emails/prepare` adds the six drafts to Preview, once. Jackson can
never send them: the `email_is_yours` rule refuses them. The Home sales kit card has a
"Cold emails to Preview" button.

## Tests
test_offer_emails covers:
- the two sequences cover the offers that had none;
- each runs on days 1, 3 and 8;
- every email has the opt-out, the postal address and the booking link;
- no $, %, revenue, guarantee or clients appear;
- six drafts are added once, and sending them is refused;
- a viewer can't prepare them;
- the kit card button works on desktop and phone.
