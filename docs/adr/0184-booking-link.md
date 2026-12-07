# ADR-184: paste the booking link once; every Steady Ventures draft gets it

## Context
Most Steady Ventures drafts carry Steady's booking placeholder: posts, held ad
creatives and email drafts (ADR-162, 175, 178, 181, 183). The post guard told Steady to
paste the link "on Steady Ventures", but there was no place to paste it. The offer site
and the demos page also showed a placeholder link.

## Decision
`booking.py` keeps one link per tenant: a MemoryRecord with key
`booking_link:steady-ventures`. It must be a full https:// address, with no spaces or
brackets.

Saving the link (`PUT /app/marketing/booking`) puts it in place of Steady's
placeholders in every unposted Steady Ventures draft. It also replaces the link it
supersedes, if there was one. A changed draft loses its approval: the Preview hash no
longer matches, `approved` goes back to `in_review`, and approver and date are cleared.
A held draft stays held. A prospect's demo placeholder
(`[BOOKING LINK: PLACEHOLDER demo page]`) belongs to the prospect and is never touched.

Every prepare endpoint fills new drafts the same way. `site.html` and `portfolio.html`
use the link. While it is missing, "This week" asks for it and counts the drafts waiting.
The sales kit card on Home has the field at the top.

Nothing is posted, sent or launched.

## Tests
test_booking_link covers:
- one save fills every Steady placeholder;
- held stays held, and the demo placeholder is untouched;
- posting moves from `checkout_placeholder` to `preview_first`;
- the site and demos pages carry the link;
- a new link replaces the old one, and later drafts get it;
- bad links are refused, and a viewer can't set it;
- the card works on desktop and phone.
