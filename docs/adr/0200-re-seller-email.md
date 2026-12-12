# ADR-200: Seller email through Resend, one approval per campaign, a daily cap

## Context
Steady widened Real Estate from drafts-only to sending, with every send still going
through his approval. Email is the first live channel: no consent is needed under
CAN-SPAM, but every message must carry a postal address, a working unsubscribe link and
an honest subject, and opt-outs must stop the next send.

## Decision
`re_email.py` and the routes `GET /app/re/email`, `POST /app/re/email/campaign` and
`POST /app/re/email/reply`. The Lead Hub gets a "Seller email (Resend)" panel.

1. **Write one email.** Subject and body take `{first_name}`, `{address}`,
   `{sender_name}`, `{postal_address}` and `{unsubscribe_url}`. A default is filled in.
2. **Gate first.** Every skip-traced owner with an email goes through the compliance gate
   (ADR-199) for email. Anyone who fails is left out, and the panel lists who and why
   (no postal address yet, opted out, "RE:" subject, Global Stop...).
3. **Prepare, send nothing.** The owners who pass become CRM contacts (source
   `public_record`, migration 0042; lawful basis `legitimate_interest`; the trace's
   source kept). One campaign is created with a daily cap (1-100) and a most-in-campaign
   cap (1-200). The worker's existing prepare task renders each message and runs the
   CAN-SPAM review again. Preview shows every message: to, subject, full body.
4. **One yes.** "Approve and send N (max X a day)" calls the existing campaign approve
   route (ADR-168): the press is recorded as the outbound approval, and the database guard
   still refuses a send without it. "Cancel campaign" stops at the next message.
5. **Send-time recheck.** The send worker re-runs the gate for each Real Estate message
   right before it goes, as well as the existing opt-out, daily-limit and claim checks. A
   message that no longer passes is skipped with the reason.
6. **Outcomes.** Each sent email adds a "sent" outcome on its lead (insert-only, so the
   worker may write it), so the pipeline board's Sent column is real. Prepared messages
   count as "Outreach queued"; approved, not yet sent, as "Approved".
7. **Replies.** On a sent message, paste the reply and press Log reply. A reply that
   reads as an opt-out ("stop", "unsubscribe", "remove me"...) suppresses the owner on
   every channel and marks the lead dead; anything else logs "replied".

Without `RESEND_API_KEY` and `RESEND_FROM` the sender is the labelled MOCK: messages are
marked sent with a `mock-` id and nothing leaves. Bounces and complaints come back
through the existing Resend webhook (needs `RESEND_WEBHOOK_SECRET`) onto the suppression
list. Unsubscribe links need `UNSUBSCRIBE_SECRET` and `PUBLIC_BASE_URL`.

## Not done here
- Automatic reply capture (inbound email parsing). Replies are pasted by a person.
- Sequences and follow-ups: one email per campaign.

## Consequences
- Steady sees every email before anything is sent, and the cap bounds a day's sends.
- Opt-outs after approval still stop the send (suppression check plus gate recheck).
- Test: `tests/test_re_email.py`. Screenshots: `docs/console-shots/200-re-email/`.
