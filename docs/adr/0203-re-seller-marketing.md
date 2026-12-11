# ADR-203: Seller marketing: the live form, instant follow-up, money only after a yes

## Context
ADR-191 drafted the seller landing page, follow-ups and the test plan. Steady now
wants the funnel working: leads captured, followed up at once, and whatever marketing
money he enters (none is assumed, ADR-210; $0 until he types a budget or a % of finder
fees) spent in small tests with kill and scale rules, with every dollar through Approvals.

## Decision
`re_funnel.py` and the routes `GET /app/re/funnel`, `PUT /app/re/funnel/settings` (owner
only), `POST /app/re/funnel/spend`, `POST /app/re/funnel/paid`, and the public
`GET/POST /f/{tenant}/{key}`. The Lead Hub gets a "Seller marketing" panel. A new Lead Hub
list type, "Seller form", scores 15 distress points (they asked us to contact them).

**The form.**
- Off until the owner turns it on. Turning it on needs the company and a phone (the page
  shows them) and makes a long random key. The page is the ADR-191 page with those filled
  in and its form posting to the same URL. Turning it off makes it 404 again.
- Each submission:
  - becomes a Lead Hub lead and a traced owner. The source is "Seller form on our site
    <date> (they asked us to contact them)", and condition, timeline and notes are kept;
  - when they ticked the text box, gets the consent record: consent "written", how
    ("ticked the text-consent box on our seller form") and when;
  - with no tick, gets no text consent and no text draft.
- Guards: a hidden honeypot field (a filled one is thanked and dropped), length limits,
  100 leads a day, and URL-encoded parsing only (no new dependency).

**Instant follow-up.**
- The first follow-up text (only with consent) and email (only with an email) go into
  Preview at once, filled with their first name, the address, Steady's name and company.
- If the owner ticked "Queue the first text at once", Jackson also asks to send it through
  ADR-201 as the owner who put the form live. It still needs texts switched on, the cap, a
  passing gate (consent, A2P, DNC, 8 a.m. to 9 p.m.) and the yes in Approvals. If the gate
  blocks it (no DNC check yet, say), only the drafts are made, and the page never fails.

**Money only after a yes.**
- "Ask for a yes" on a test (mail, ppc, social, d4d, calls) with an amount and what it
  buys. It is refused when:
  - no marketing budget has been entered;
  - the test hit its kill rule;
  - it would go over the test's round-1 budget (a test that earned "scale" may add up to
    25% of the reserve);
  - it would go over what is left of the marketing line.
- The ask waits in Approvals as a spend (always ask), saying Jackson buys nothing. After
  the yes, the approval is recorded (insert-only).
- "Record what I paid" adds the spend to the marketing line, refused over the approved
  amount still open for that test. The test's verdict (ADR-191) updates from it.

## Consequences
- Nothing is public until the owner says so; nothing is sent without the gate and a yes;
  no marketing money is recorded against a test without an approval covering it.
- Spend recorded straight on the Flip Deal Desk marketing line (ADR-188) is still allowed
  for costs outside the tests, and it counts toward a test's kill rule when named for it.
- Test: `tests/test_re_funnel.py`. Screenshots: `docs/console-shots/203-re-funnel/`.
