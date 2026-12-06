# ADR-176: the custom-build scope and proposal template

## Context
Steady asked for a scope-and-proposal template for custom builds, with a [PRICE]
placeholder. He sends proposals himself, and Jackson must never set a price.

## Decision
`proposal.py` builds a Markdown draft with these sections:
- what the client told us;
- in scope (a checklist);
- out of scope;
- how we'll know it's done;
- timeline;
- price;
- changes;
- what we need from you;
- who owns what;
- next step.

Placeholders:
- Every amount is `[PRICE]`: the build, the deposit, the balance and the monthly fee.
- Dates, counts and the payment link are also placeholders.
- The top note says it is a draft Steady sends himself and that Jackson never sends,
  signs or charges.
- It also says it is not legal advice.

Client and project names can come from what Steady types. They are cleaned to one plain
line: no Markdown, brackets or line breaks, at most 120 characters. So a typed name can't
fill a price or add a heading.

`GET /app/marketing/proposal.md?client=&project=` downloads it. The Home "sales kit" card
(ADR-175) has two optional name fields and a Download button.

## Tests
test_proposal covers:
- the four amounts are `[PRICE]` and no dollar figure appears;
- the sections are present;
- names are cleaned and can't fill the price;
- the download works, and another tenant is refused;
- the kit card download works on desktop and phone.
