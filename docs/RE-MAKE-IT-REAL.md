# Real Estate Team: make it real

Everything Jackson's Real Estate Team needs to go from MOCK to real. Jackson buys, registers
and signs nothing; each step below is Steady's (or his lawyer's). Costs are rough; check
each vendor's page before paying. The live version, with what is already done, is on Home
→ "REAL ESTATE TEAM" → "Make it real".

**Railway variables (names only, Steady adds them; Jackson never sets or prints them):**
`BATCHDATA_API_TOKEN`, `BATCHDATA_CENTS_PER_RECORD`, `RESEND_API_KEY`, `RESEND_FROM`,
`RESEND_WEBHOOK_SECRET`, `UNSUBSCRIBE_SECRET`, `PUBLIC_BASE_URL`, `TWILIO_ACCOUNT_SID`,
`TWILIO_AUTH_TOKEN`, `TWILIO_FROM_NUMBER`, `ELEVENLABS_API_KEY` (AI voice only, later).

| # | What | Who does it | Rough cost | Variables / where |
|---|------|-------------|------------|-------------------|
| 1 | BatchData account (property data + skip trace). Until then MOCK; the free public-record workflow keeps working | Steady signs up, adds variables | ~$0.10–0.25 per traced record; data plans vary | `BATCHDATA_API_TOKEN`, `BATCHDATA_CENTS_PER_RECORD` |
| 2 | Per-run and daily cap for paid lookups (nothing paid runs without it) | Steady, Lead Hub data panel | $0 | in the app |
| 3 | National Do-Not-Call registry access (SAN for your area codes). Until then calls and texts are blocked | Steady, telemarketing.donotcall.gov | First 5 area codes free, then ~$80–85 per area code per year | tick on the checklist |
| 4 | Pennsylvania check: PA list / telemarketer registration, Act 52 wholesaling disclosure | PA real-estate lawyer | Part of #5 | tick on the checklist |
| 5 | Lawyer review of letter, email, text and call scripts, [BRACKETED] disclosures, Act 52 text, offer/contract templates | Steady hires a PA real-estate attorney | ~$500–2,000 flat | tick on the checklist |
| 6 | Postal address for email and mail footers (CAN-SPAM) | Steady, Settings (ADR-185) | Free, or ~$10–30/month for a PO box / virtual mailbox | in the app |
| 7 | Resend account, sending domain verified (DNS), from address | Steady (DNS at the domain host), adds variables | Free to ~3,000 emails/month; ~$20/month above | `RESEND_API_KEY`, `RESEND_FROM` |
| 8 | Reply/bounce webhook and signed unsubscribe links | Steady adds variables; webhook URL is on Connections | $0 | `RESEND_WEBHOOK_SECRET`, `UNSUBSCRIBE_SECRET`, `PUBLIC_BASE_URL` |
| 9 | Twilio account and a local number | Steady signs up, buys the number, adds variables | ~$1–2/month per number; texts ~1¢ + carrier fees; calls ~1.5¢/min | `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM_NUMBER` |
| 10 | A2P 10DLC brand + campaign registration (texts blocked until registered) | Steady in Twilio, then types the campaign ID on the compliance panel | One-time brand fee ~$4–50, ~$15 campaign vetting, a few $/month | in the app |
| 11 | AI voice calls (consented owners only) + the lawyer's written sign-off. Default for cold owners: a person dials, or mail | Steady and the lawyer | ElevenLabs ~$5–22/month plus minutes | `ELEVENLABS_API_KEY`, sign-off on the compliance panel |
| 12 | Mail vendor, or print and mail yourself from the CSV | Steady picks one | Postcards ~$0.60–1.00, letters ~$1.00–1.50, postage included | tick on the checklist |
| 13 | Seller form live with company name and phone | Steady, Seller marketing panel | $0 (own domain ~$12/year, optional) | in the app |
| 14 | Marketing budget entered so the $50k tests can ask for a yes | Steady, Flip Deal Desk | Your $50k, spent only after each yes | in the app |
| 15 | Approve the Real Estate Team agents you want on | Steady, More → Proposed agents | Model cost per run, shown on each card | in the app |

Order that unblocks the most, soonest: 6 → 7–8 (email to owners with email addresses) →
12 (mail needs no consent) → 3–5 (DNC + lawyer, before any call or text) → 9–10 (Twilio +
A2P) → 1–2 (paid data only once the free workflow is too slow) → 11 last.
