# ADR-135: the connections audit

## Context
Steady asked for an audit of every environment variable and connector in the code against
Console > More > Connections. Each one should show LIVE, MOCK or ERROR with the exact Railway
variable name, what breaks without it, a working Test and a plain-words fix.

## Findings
- The code reads about 100 variables. All connector variables were on Connections, except
  `JARVIS_VOICE_ID` (Jarvis's voice).
- The core settings (sign-in, database, budget caps, secrets) weren't shown anywhere.
- Three connectors had no Test: the Whop webhook, DNS, and file storage.
- File storage claimed S3: `S3_BUCKET` is read, but an S3 store was never built, so the row
  would have said LIVE while files stay on the Railway disk.

## Decision
- **What breaks:** every connector carries `without`, one plain line on what stops working
  when it isn't connected. Connections shows it on every row that isn't LIVE, next to
  "needs X in Railway".
- **A Test for every connector:**
  - Whop webhook: checks that the secret is a Whop secret (`ws_…`/`whsec_…`);
  - DNS: one DNS-over-HTTPS lookup;
  - file storage: writes and reads a probe on the disk.
  A test now asserts no connector is left without a test or a "without" line.
- **Jarvis voice** is its own connector (`ELEVENLABS_API_KEY` + `JARVIS_VOICE_ID`).
  - Its Test reads the voice from ElevenLabs without speaking or paying.
  - The City's Jarvis panel shows a voice status line ("Voice: MOCK (set JARVIS_VOICE_ID in
    Railway)" or "Voice: LIVE").
  - It has a **Test voice** button that speaks one short line after a confirm.
- **File storage** is honest: "Railway disk; S3 not built". It is always MOCK, and
  `S3_BUCKET` is listed as optional and unused.
- **Core settings** (`GET /admin/settings`, owner/admin): each core variable by name, set or
  not, required or optional, and what breaks without it. Values are never returned.
  Connections lists them under the connectors.
- **Resend in plain words:**
  - 401: "Resend rejected RESEND_API_KEY: create a new key at resend.com/api-keys and replace
    it in Railway";
  - sending-only key: says so;
  - unverified sender domain: points to resend.com/domains.
