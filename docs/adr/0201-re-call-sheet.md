# ADR-201: Call sheet first; texts and AI-voice calls through Twilio, each with a yes

## Context
Steady wants Jackson to text and call sellers, with every send or call through his
approvals. The call sheet comes first so a person dials. AI voice is allowed only with
documented consent and a lawyer's review: the FCC treats AI voices as artificial voice
under the TCPA. For cold consumers the default is a person dialing, or a letter.

## Decision
`re_calls.py` and the routes `GET /app/re/calls`, `PUT /app/re/calls/settings` (owner
only), `POST /app/re/calls/log` and `POST /app/re/calls/send`. A worker task `re_dial`
sends one approved text or AI call. The Lead Hub gets a "Call sheet" panel.

**Call sheet.**
- One ranked list of traced owners with a phone: callbacks that are due first, then
  numbers that pass the call gate now, then by lead score.
- Each row has:
  - the owner, the property facts (price, ARV, rehab, 70%-rule max offer, sale date,
    lists);
  - the call gate right now (DNC checked in the last 31 days, 8 a.m. to 9 p.m. their
    time, not opted out, Global Stop off). A tap-to-dial link shows only when it passes;
    otherwise "Don't dial" and why;
  - the script for the lead type (ADR-194), and objection answers;
  - disposition buttons: no answer, voicemail, not interested, call back (needs a time),
    interested, appointment, wrong number, do not call; plus a note.
- Logging a dial is refused when the number may not be called (wrong number and do not
  call can always be logged). A connected call or voicemail adds a "sent" (contacted)
  outcome on the lead; an appointment adds "appointment"; "do not call" is an opt-out on
  every channel at once (ADR-199). Wrong numbers and opt-outs drop off the sheet.

**Texts and AI-voice calls.**
- The kill switch: texts and AI calls each start off. Only the owner turns them on, and
  only with a per-day cap (texts up to 200, AI calls up to 50).
- Asking: the exact words are required. The gate runs for that channel with those
  words: texts need a written-consent record, the A2P attestation and STOP wording; AI
  calls need written consent, the lawyer's review and an artificial-voice disclosure;
  both need who is calling, DNC, hours and no opt-out. The cap is checked too.
- Approval: the worker asks in Approvals (outbound) with exactly who (name and the last 4
  digits), what (the words) and when (right after the yes, inside 8 a.m. to 9 p.m. their
  time).
- After the yes, the worker checks the kill switch, the cap and the gate again, then
  sends through Twilio. Without `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN` and
  `TWILIO_FROM_NUMBER` it is a labelled MOCK (`mock-` reference, nothing leaves). Each
  send is recorded (insert-only) and adds a "sent" outcome on the lead.
- Global Stop blocks every channel through the gate.

## Not done here
- ElevenLabs voices: AI calls use Twilio's text-to-speech `<Say>`, which states it is an
  artificial voice. A cloned or human-sounding voice is out until a lawyer approves it.
- Inbound text replies other than STOP still open a support ticket (existing webhook).

## Consequences
- People dial; the system never dials a consumer on its own.
- No text or AI call without the owner's switch, a cap, a passing gate twice and a yes.
- Test: `tests/test_re_calls.py`. Screenshots: `docs/console-shots/201-re-calls/`.
