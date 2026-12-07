# ADR-183: organic post drafts for custom builds and the AI sales coach

## Context
Organic Facebook posts are free. Only the missed-call bundle had post drafts (ADR-162),
and the other two offers' ad creatives are held drafts that never go out as posts
(ADR-175).

## Decision
`offer_tests.ensure_posts` adds 8 ordinary post drafts to Preview, once: 4 per offer,
one per angle. Each post is the angle's hook, the offer's promise and the free-consult
line.

Each post carries the booking-link placeholder. So the existing `checkout_placeholder`
rule refuses it until Steady pastes the real link, and then each post still needs his
yes in Preview. No prices, results or clients are claimed.

`POST /app/marketing/posts/prepare` adds the drafts. The Home sales kit card has a
"Posts to Preview" button.

## Tests
test_offer_posts covers:
- eight drafts are added, once, none for the missed-call offer and none held;
- posting one is refused with `checkout_placeholder`;
- a viewer can't prepare them;
- the kit card button works on desktop and phone.
