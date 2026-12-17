# ADR-244: The Make It Command sales team, first piece

## Context
Steady (Dec 17): Jackson's first goal is making money by selling Make It, Steady University
and the replay feature; "I want Jackson the best sales person ever". He asked to build the
sales team first ("okay lets start with sales team"), starting with the Make It cold email
and the n8n reply handler from the sales-team plan (Claude Doc "AI sales team and marketing
agency plan").

"Make It" here is Make It Command (makeitcommand.com), Steady Ventures LLC's brand for the
websites, apps and AI systems Steady builds for other businesses. Not the Make It AI
Business Blueprints manuals.

Jackson already has: cold sequences as Preview drafts that it can never send (ADR-181),
hashed permanent opt-outs (Suppression), a CRM with a lawful basis on every contact, and
n8n as its hands (ADR-239). Instantly runs the sending (ADR-162) and can post every reply to
a webhook (developer.instantly.ai/guides/webhook-events: `reply_received` carries
`lead_email`, `reply_subject`, `reply_text`, `campaign_name`, `unibox_url`, and lead labels
such as `lead_unsubscribed`, `lead_interested`, `lead_meeting_booked` arrive as their own
`event_type`).

## Decision
- `make_it_sales.SEQUENCE`: three Make It Command emails (days 1, 3, 8), same shape and
  rules as ADR-181: plain text, one real detail about the business, a free 15-minute call,
  postal address and `Reply STOP` in every email (CAN-SPAM), no prices, results or clients
  claimed (FTC), demos labelled DEMO. Signed "Make It Command (Steady Ventures LLC)".
  `POST /tenants/{t}/app/marketing/make-it/prepare` puts them in Preview once, under the
  Steady Ventures business. Steady loads them into Instantly himself.
- New n8n template `sales-instantly-replies` (`reaches_people: false`): an n8n webhook
  Instantly posts to -> a Code step that keeps only the fields Jackson needs -> the Jackson
  hook as a new event `sales.reply` (business `steady-ventures`).
- `sales.reply` (n8n_bridge -> make_it_sales.handle_reply):
  - Sorts the reply: Instantly's own label first, else simple rules on the lead's own words
    (the quoted thread and our own opt-out line are cut first, so our "Reply STOP" never
    reads as theirs). Kinds: interested, question, booked, not_now, not_interested, stop,
    wrong_person, out_of_office, bounced, other. Rules, not an AI model: it runs with no
    key, costs nothing, and a test pins every case. A wrong guess leans safe: anything with
    the word "stop" is opted out.
  - CRM: finds the contact by email or adds it (source `public_business_listing`, basis
    `legitimate_interest`, the campaign in source_ref), moves its stage (replied, meeting,
    lost; never out of won), and adds a dated note with their words.
  - stop, not_interested, bounced: email Suppression for good (hashed).
  - interested, question: a reply drafted in Preview (an email ContentItem, so the content
    route refuses to post it: 409 `email_is_yours`) with their words, the Instantly thread
    and the booking-link and postal-address blanks to fill.
  - A City event `sales.reply` and an audit row. The same webhook twice is filed once.
- Nothing in this ADR sends, texts, calls or buys anything.

## Consequences
- Once Steady has Instantly, warmed inboxes, a lead list, a booking link and a postal
  address, and N8N_API_KEY is set: prepare the drafts, load them into Instantly, install
  and turn on `sales-instantly-replies`, and paste its address into Instantly's webhooks.
  Each of those is his step or waits for his yes.
- Answering stays his: he replies from Instantly's inbox (`unibox_url` is on each draft).
- Next pieces from the plan: booking calls (calendar link and reminders), checkout, then the
  same reply handler for Steady University and the replay feature once their offers are set.
