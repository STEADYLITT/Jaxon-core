# ADR-156: More opens on the first sale; on a phone, the next step comes first

## Context
Steady asked for the first-sale page to be the default landing of More, and for the
single "Do this next" step to be at the very top of Home on a phone. Before this, More
already started with the first-sale card, but nothing else on More was one tap away, and
on a phone Home opened with Overnight and the Reality card, so the next step sat below
the fold.

## Decision
- More always opens scrolled to the top, on the first-sale page (`#ready44`). Under its
  steps, a row of quick links jumps to the rest of More: Approvals, Connections, Payments,
  Whop webhook, Proposed agents, Global Stop.
- On a phone (max-width 640px), Home's first section is the one "Do this next" box
  (`#next-top`), with the sales-check line from ADR-155. The Reality card then leaves it
  out, so it is shown once. Desktop is unchanged: Overnight first, the box inside Reality.
- "Every step" in the box still opens More on the first-sale page.

## Not changed
No API changes. Nothing posted, sent or charged.

## Tests
`tests/test_more_landing.py` (4): the phone order and no duplicate, desktop unchanged,
More lands on the first-sale page from anywhere on Home and its links scroll to their
sections (desktop and phone). Screenshots: `docs/console-shots/156-landing/`.
