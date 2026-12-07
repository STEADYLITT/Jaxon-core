# ADR-199: Compliance gate for every Real Estate outbound

## Context
Steady widened real estate from drafts-only to email, texts and calls, all still through
approvals. Each outbound must pass one gate first. Anything that fails is blocked and the
gate says why.

## Decision
`re_gate.py` and the routes `GET /app/re/gate`, `PUT /app/re/gate/settings` (owner only),
`POST /app/re/gate/check` and `POST /app/re/gate/opt-out`. The Lead Hub gets a gate panel,
and each traced contact gets per-channel gate buttons and an Opt out button.

**Checks by channel.** All five channels (mail, email, text, call, AI-voice call) first
check:
- Global Stop is off;
- the person is not on the internal suppression list;
- business vs consumer is recorded (consumer rules apply either way, [LAWYER VERIFY]);
- the Act 52 wholesale disclosure placeholder is present when the owner says the company
  wholesales.

Then each channel adds its own checks:

| Channel | Extra checks |
|---|---|
| Mail | a mailing address of record; when there are words, who it is from and an opt-out line |
| Email | a valid address; the CAN-SPAM postal address (ADR-185); `UNSUBSCRIBE_SECRET` and `PUBLIC_BASE_URL`, so unsubscribe links can be made; a footer with the postal address and unsubscribe link; an honest subject line |
| Call | a phone number; a National + PA Do-Not-Call check that was clear within 31 days; 8 a.m. to 9 p.m. in the recipient's time zone (the contact's own, else from the state); the script says who is calling and from which company |
| Text | everything a call needs, plus a written-consent record (when and how); the owner's attestation of a 10DLC/A2P-registered number, with the campaign ID; STOP wording |
| AI call | everything a call needs, plus written consent for an artificial voice; the owner's record that a lawyer reviewed AI-voice calling (the FCC treats AI voices as "artificial voice" under the TCPA); the AI disclosure in the script |

Cold consumers get a person dialing or a letter, not an AI call.

**Opt-outs.** Replies like "stop", "don't call", "remove me", "unsubscribe" and "take me
off", or the Opt out button:
- immediately add the phone and email to the permanent, hashed suppression list for every
  channel, mail included;
- log a "dead" outcome on the lead;
- are audited.

A reply that doesn't read as an opt-out ("maybe later") is not treated as one.

**Do-Not-Call registry.** The national and PA registry adapter is MOCK until Steady has
registry access. Until then, a check is the date it was checked by hand.

**Disclosures.** The call opening, AI voice, Act 52, text STOP, email footer and mail
opt-out texts are placeholders marked [HAVE A LAWYER VERIFY].

**Audit.** Every gate decision is an `AuditEvent` (`re.gate_checked`) recording the lead,
the channel, pass or fail, and every reason it was blocked. It never stores the phone number
or email. The gate panel shows the last 30 decisions.

**Contacts.** Contacts now record:
- consumer or business;
- time zone;
- consent date;
- how consent was given.

The pipeline's "Passed compliance" stage (ADR-197) and the daily run's letter drafts now use
the gate.

## Consequences
- ADR-200 to ADR-203 (email, text, calls, mail) send nothing that hasn't passed this gate at
  send time.
- Steady's to-dos:
  - registry access (FTC SAN and PA list access);
  - 10DLC/A2P registration;
  - a PA lawyer's review of every [LAWYER VERIFY] placeholder.
