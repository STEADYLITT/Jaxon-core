# ADR-235: the wholesaling machine: seller follow-up cadence and buyer email drafts

## Context
Jackson finds, comps and scores deals (ADR-234) and drafts a first letter per traced owner
(ADR-197). Most seller deals close after several touches, and a wholesaler's money comes from
getting each deal in front of the right cash buyers fast. Both were manual: no follow-up
schedule, and the buyers list (ADR-195) only matched buyers one deal at a time.

## Decision
`re_dispo.py`:
- **Follow-up cadence** from logged outcomes only: after the first "sent", touches on day 3
  (call), 7 (text), 14 (letter), 30 (call), 60 (letter), 90 (letter). It stops at a reply,
  appointment, offer, contract, assignment or dead. Warm leads (replied, appointment, offer)
  get a callback every 7 days since their last logged step.
- The channel is what the trace record allows: a text needs written consent and a DNC check
  in 31 days, a call needs the DNC check; otherwise a letter to the mailing address of record.
- `draft_due` puts each due touch in Preview through `re_outreach.draft`, numbered ("touch 3")
  so a later letter isn't mistaken for the first. Up to 15 a day.
- **Buyer emails** for a BUY: contract price = the wholesale exit (70% of ARV less rehab
  less a $10,000 fee) or the asking price if lower; buyer price = contract + fee. Each
  opted-in buyer who fits the buy box and has an email gets one draft in Preview, with ARV
  and rehab labelled estimates and the Act 52 buyer disclosure placeholder. Without a
  recorded licensee each draft starts "INTERNAL ONLY". Skipped buyers say why.
- The daily run drafts due follow-ups and buyer emails for the day's new BUYs (ADR-234
  alerts), up to 25. Home shows follow-ups due with a "Draft due follow-ups" button and a
  "Draft buyer emails" button on each BUY.
- **Buyers from a spreadsheet**: a CSV (name, email, counties, max price, agreed, and the
  other buy-box columns) is imported in one step. Only rows marked as agreeing to get deals
  are added; a known email updates that buyer; skipped rows say why.
- `POST /app/re/wholesale/buyers/import`, `GET /app/re/dispo`, `POST /app/re/followups/draft`,
  `POST /app/re/wholesale/deal/{lead_id}/blast`.
- The go-live checklist (ADR-205) adds RentCast (key and monthly limit) and the buyers list,
  and BatchData's cost line now quotes its pricing page.

## Guardrails
Drafts only: nothing is sent, called, texted or mailed. Every send still needs Steady's yes and
passes the compliance gate (ADR-199). No person is looked up; contacts are only what was
recorded from public records.

## Tests
`test_re_dispo.py`: the cadence from outcomes, the channel fallback, numbered drafts made once,
one buyer draft per fitting buyer with reasons for the rest, INTERNAL ONLY without a licensee, the CSV import (agreed rows only, email updates).
`test_re_team.py`: the two new checklist items and variables.
