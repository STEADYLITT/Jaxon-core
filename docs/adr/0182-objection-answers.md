# ADR-182: objection answers for custom builds and the AI sales coach

## Context
The founder-led call script (ADR-164) answers objections for the missed-call bundle only.
The ad tests, cold emails and proposal now reach custom-build and sales-coach prospects
too, so Steady needs answers for those calls.

## Decision
`objections.py` holds six answers per offer, for the two offers the script doesn't cover.

The rules:
- agree first, then answer with what's true;
- name no number you can't back;
- end with the next step, the free 15-minute consult.

Prices stay in the written proposal. Results and close rates are never quoted: the coach
pilot's numbers are mentioned only once they are real.

`GET /app/marketing/objections.md` downloads the sheet. The Home sales kit card has a
button for it.

## Tests
test_objections covers:
- the sheet covers both offers, with six answers each;
- no $, % or numbers appear (the consult length aside), and no guarantee, revenue or
  clients claims;
- the download works;
- the kit card button works on desktop and phone.
