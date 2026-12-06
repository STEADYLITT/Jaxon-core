# ADR-179: the offer page lists the filled demos, labelled DEMO

## Context
The one-page offer site draft (ADR-162) only has "Real builds" placeholders until Steady
sends his real build links. The four demos he fills in (ADR-177) were only on their own
page.

## Decision
`site_html` takes the portfolio slots, and the download route passes them in.

Filled demos show in their own "Demos" section:
- The section is separate from "Real builds".
- Each demo is marked **DEMO** and links out with nofollow.
- The section opens with the same "Not a client project; no results are claimed" line.

With no demos filled in, the page is unchanged. The real-build placeholders stay as
they are, so demos are never presented as client work.

## Tests
test_portfolio has a new test:
- the offer page has no Demos section before a save;
- after a save it has exactly one DEMO line, with the label line;
- the real-build placeholders are still there.

The marketing suite passes.
