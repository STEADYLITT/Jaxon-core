# ADR-180: "What Jackson would do this week" asks for the demos

## Context
Only Steady can name his four Base44 demos (ADR-177). Until he does, the demos page and
the offer page's Demos section stay placeholders. Nothing on Home told him that.

## Decision
`this_week` adds a "you" item while fewer than four demo slots are filled. The item reads
"Fill in your Base44 demos on the sales kit card (N of 4 done)" and explains that each
demo is shown as a DEMO. The item disappears once all four slots are filled. The count
comes from the saved slots, so it shows real numbers only.

## Tests
test_portfolio has a new test:
- the item shows "0 of 4 done" for a new tenant;
- it is gone after four saves.

The marketing, pilot and home suites pass.
