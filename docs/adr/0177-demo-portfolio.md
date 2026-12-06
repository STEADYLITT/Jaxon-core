# ADR-177: a portfolio page of four Base44 demos, labelled DEMO

## Context
Steady asked for a portfolio page that lists his four Base44 demos. They must be clearly
labelled as demos, with no invented clients or results. The repo doesn't know the four
demos, so Jackson can't fill them in itself.

## Decision
`portfolio.py` keeps four slots that Steady fills in. Each slot has:
- a name;
- an https link;
- one line on what the demo shows.

Each slot is stored as an owner fact in memory, and a new save replaces the old one.

On the page:
- Every card carries a DEMO tag and the line "A demo Steady built on Base44 to show
  what's possible. Not a client project; no results are claimed."
- Empty slots stay as marked placeholders.

A save is refused (422, `not_a_demo`) when:
- the name or the line reads as a result or a client: %, $, revenue, ROI, profit,
  increased, grew, doubled, tripled, leads generated, testimonial, guarantee, "our client";
- the link isn't https.

The API:
- `GET /app/marketing/portfolio` returns the slots.
- `PUT /app/marketing/portfolio/{1-4}` saves a slot.
- `DELETE /app/marketing/portfolio/{1-4}` clears a slot.
- `GET /app/marketing/portfolio.html` downloads a noindex draft page with everything
  escaped.

The Home sales kit card has the four slots, Save buttons, a filled count and the download.
Nothing is published.

## Tests
test_portfolio covers:
- empty slots are placeholders;
- all four cards say DEMO and the page is noindex;
- save, replace and clear work;
- HTML is escaped;
- eight kinds of claims and bad links are refused;
- slot range and the viewer role;
- the kit card on desktop and phone, including a refused claim.
