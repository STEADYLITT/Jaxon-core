# ADR-202: Direct mail batches (letters and postcards)

## Context
Mail is the cold channel that needs no consent, so it is the default for cold consumers.
It still has to say who it is from, carry an opt-out line and, when Steady wholesales,
the Act 52 placeholder. Jackson does not print or mail; Steady or a mail vendor does.

## Decision
`re_mail.py` and the routes `GET /app/re/mail`, `POST /app/re/mail/batch`,
`GET /app/re/mail/batch/{id}.csv` and `POST /app/re/mail/batch/{id}/mailed`. The Lead Hub
gets a "Direct mail" panel.

- **Make a batch:** letter (ADR-194 wording) or a new postcard, for every traced owner
  with a mailing address of record, up to a "most pieces" cap (1-500). Steady's name,
  company and phone fill those brackets; the letter says "This is [name] with [company]"
  so the gate's who-it's-from check passes. Legal wording stays in [BRACKETS].
- **The gate for mail** runs on each piece with its exact text. Anyone who fails is left
  out with the reason (opted out, no address, missing Act 52 placeholder, Global Stop).
  MLS-listed leads are left out: only the listing agent is contacted.
- **Opt-outs now cover the postal address:** an opt-out also suppresses the owner's
  mailing address (hashed), so a mail-only owner who says stop gets no more mail.
- **Preview:** each piece is a `seller_letter` or `seller_postcard` draft in Preview,
  waiting for Steady's yes. The pipeline board counts them as Outreach queued.
- **CSV:** name, mailing address, property address, format, whether it is approved
  ("NOT APPROVED - do not mail" otherwise) and the text, for Steady or a mail vendor.
- **Mark mailed:** only approved, not-yet-mailed pieces are marked; Steady types the real
  cost per piece ($0-$10). Each becomes a "sent" (mail) outcome on its lead; the cost
  goes on the board's Sent stage. The same piece is never marked twice.

## Not done here
- A mail vendor API (Lob, PostGrid, Click2Mail): Steady mails from the CSV until he picks
  one and approves its cost.

## Consequences
- Test: `tests/test_re_mail.py`. Screenshots: `docs/console-shots/202-re-mail/`.
