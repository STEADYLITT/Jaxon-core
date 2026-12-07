# ADR-193: Skip trace, manual first, paid providers MOCK

## Context
Steady's PA Wholesale OS (Base44) has a Skip Trace module that isn't built. To reach an
owner, heir or executor he needs their mailing address and, where allowed, a phone. Paid
skip-trace services (BatchData and others) cost money per record, and no key is approved.
Rule Zero: Jackson never invents or guesses anything about a person.

## Decision
`re_skip.py` and `/app/re/skip...`, shown under the Lead Hub card (ADR-192).

### Provider adapters
- A small `Provider` interface (`status()`, `trace(lead)`, `info()`), with two today:
  - **Manual** (LIVE, $0): returns the public-record checklist.
  - **BatchData** (MOCK without `BATCHDATA_API_TOKEN`): returns no people and says so.
    With a key it still never runs from here; a paid lookup goes through the existing
    ADR-046 route, which shows the cost and waits for Steady's yes in Approvals.
- Another provider plugs in by adding a class. No credits are bought and no people-search
  site is searched in bulk.

### Manual workflow
- "Trace owner" on any hub lead puts it on the queue (once). The owner name is kept only as
  the list printed it.
- Each lead gets a checklist of six public records, with the official link from the county
  guide: assessment (owner of record, mailing address), Recorder of Deeds, court dockets
  (the county's, else the statewide UJS portal), Register of Wills, tax claim, legal
  notices. The one that fits the list goes first: wills for probate, dockets for
  foreclosure and sheriff, tax for tax lists. A county not in the guide says "use only the
  county's own site".
- Each step records done, what was found, and where. A finding without "where" is refused.
- Contacts: name as the record shows it, role (owner, heir, executor, attorney), phone,
  email, mailing address, and the source (required).

### DNC and consent per contact
- Do-Not-Call: not checked, checked and clear (with the date), or listed. Consent for texts:
  none or written.
- What the record allows, shown on each contact:
  - **Mail** if there is an address.
  - **Call** only if the number was checked against the DNC lists in the last 31 days and
    is clear.
  - **Text** only if a call is allowed and written consent is recorded.
- The rules list ends with "[HAVE A LAWYER VERIFY]": TCPA, the PA Telemarketer Registration
  Act and Act 52.

## Consequences
- Steady and Akeem can trace owners today for free, with a record of every source.
- Nothing is called, texted or mailed by Jackson; outreach drafts (ADR-194) read these flags.
- A paid provider needs Steady's yes and a key; the cost is shown first.
