# ADR-191: Flip Deal Desk, the seller-lead funnel (drafts only)

## Context
Steady and Akeem need a steady flow of motivated sellers. Steady asked for these, all as
drafts:
- a "we buy houses" landing page with Pennsylvania-compliant wording and no false claims;
- a lead form;
- follow-up texts and emails that wait for his approval;
- a plan for the $50k marketing budget, split into small tests with kill and scale rules.

There is zero spend and zero sending without his explicit yes.

## Decision
`flip_funnel.py` and the routes `/app/flip/funnel...` provide each piece.

### Landing page
- A self-contained HTML file to download (`landing.html`). It has a noindex meta tag,
  sends an `X-Robots-Tag` header and carries a DRAFT banner. It is not published anywhere.
- Every fact only Steady, Akeem or their broker can confirm is a bracketed placeholder:
  - company name, phone and email;
  - the license disclosure, if Akeem holds a PA license;
  - which closing costs they pay;
  - the privacy wording.
- What the wording does:
  - It says they buy for their own account, are not the seller's agent, and don't sell
    contracts. Assigning a contract needs a PA license under Act 52 of 2024.
  - It says plainly that a cash offer for a house needing work is usually below a
    fixed-and-listed price, and that listing may get the seller more.
  - It carries the Equal Housing Opportunity line.
  - It makes no "highest price", "guaranteed" or fixed-closing-speed claims. A test
    checks a list of these phrases.

### Lead form
- Name, phone, optional email, property address, condition, timeline and notes.
- Text-message consent is a separate checkbox. It is unchecked, optional, and says
  consent isn't required to get an offer, plus the message and data rates note and STOP.
- The form posts nowhere until Steady decides where leads go.

### Follow-ups
- Three texts and three emails, each with a send-when note.
- They go into Preview as email-channel drafts, so the existing `email_is_yours` refusal
  means Jackson can never send them. ContentItem has no SMS channel, and adding one would
  need a migration and a sending path; neither is wanted.
- Texts carry "Reply STOP". Emails carry an unsubscribe and mailing-address placeholder.

### Marketing plan
- 20% of the budget ($10k of $50k) tests five channels; the other 80% stays in reserve
  until a test wins. The channels are:
  - direct mail to a public list;
  - Google search ads;
  - Facebook / Instagram ads;
  - driving for dollars plus mail;
  - calls or texts only to opted-in or replying people.
- The cost limit comes from Steady's own numbers, not invented benchmarks. The most he'll
  pay for one deal under contract is 10% of his profit per deal (his estimate, default
  $30k, so $3k).
- Kill rule: stop a test when its budget is spent with no contract and fewer than 2
  appointments.
- Scale rule: when cost per contract is within the limit, double the test next month, up
  to 25% of the reserve.
- Verdicts are worked out from the spend Steady records on the marketing budget line
  (by test name), plus the leads, appointments and contracts he types in.

## Consequences
- Nothing is published, sent, bought or launched. Every test is started by Steady
  himself.
- Wiring the form to a live inbox, and sending texts through a provider, are later steps
  that need Steady's yes. Texting also needs a consent record per number.
