# ADR-194: Seller outreach drafts (letters, texts, call scripts)

## Context
Once a lead is found and its owner traced (ADR-192, ADR-193), Steady and Akeem need words
to reach the seller: a letter, a text and a call script, fitted to why the house is on a
list (estate, foreclosure, tax, code, absentee, driving for dollars). His Base44 app has
Dialer, SMS and Direct Mail modules; Jackson only writes the words. Brief: drafts in
Preview; nothing called, texted, mailed or posted by Jackson; DNC/TCPA and Act 52 wording
as editable placeholders flagged "have a lawyer verify".

## Decision
`re_outreach.py` and `/app/re/outreach...`, shown under the Lead Hub card.

### Templates
- Nine lead types x three channels (letter, text, call script), readable and copyable.
- Each letter says why the owner is getting it, plainly; offers a written as-is cash offer;
  says a cash offer is usually less than a fixed-up house would list for and that listing
  may get them more; ends with the company bracket, an `[ACT 52 DISCLOSURE ...]` bracket,
  an `[OPT-OUT ...]` bracket, and Equal Housing Opportunity.
- Foreclosure and sheriff letters point to free HUD-approved housing counselors. Probate
  letters are gentle ("no rush").
- Texts are one short message with "Reply STOP to opt out" and a `[TCPA wording]` bracket.
- Call scripts start with the DNC check and calling hours, then ask and listen, are honest
  about price, and say how to stop. They never promise a price, a closing date or an end to
  a foreclosure.
- MLS-listed homes: no letter, text or call to the owner; Akeem goes through the listing
  agent.
- Every legal line carries `[HAVE A LAWYER VERIFY]`. A no-claims check ("highest price",
  "guarantee", "stop foreclosure", "save your home", "close in 7 days"...) runs on every
  draft.

### Drafting for a lead or a person
- "Letter draft" on any hub lead: to "Property Owner" at the property.
- On a traced contact (ADR-193), the buttons follow the record:
  - **Letter** only with a mailing address;
  - **Call script** only after a Do-Not-Call check in the last 31 days;
  - **Text draft** only with that check and written consent.
  The API refuses the rest with the reason.
- Drafts go to Preview (`ContentItem`, channel `email`, kind `seller_letter/text/call`),
  where posting is refused: Steady sends them himself. Each draft is made once.

## Consequences
- Ready-to-use words for every lead source, with the legal parts left to his lawyer.
- No outreach happens through Jackson; a dialer, SMS or mail vendor would need Steady's yes.
