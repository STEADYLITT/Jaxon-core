# ADR-209: The investor portal API

## Context
Superseded in part by ADR-213: her view shows only what she funds (price line + fee line), her return %, the amount returned, the expected return date and the status, and BLOCKED deals never reach the portal.

The investor portal is a separate Base44 app. Jackson only provides its API. The portal shows the investor:
- the numbers on the deals Steady shares;
- her yes/no;
- the money she says she sent.

Rule Zero applies: her reports are claims until Steady checks the bank.

## Decision
**Auth and mode:**
- Public routes under `/portal/v1` take `Authorization: Bearer <INVESTOR_PORTAL_TOKEN>`. The token must be at least 24 characters and is compared in constant time.
- The token serves one tenant, `INVESTOR_PORTAL_TENANT_ID`, bound for row-level security.
- Until both variables are set, every route answers 503 MOCK.
- The routes are rate-limited like the other public pages.

**Routes:**
- `GET /deals` and `GET /deals/{id}` return only deals Steady shared (`PUT /app/flip/deals/{id}/portal`), and only on our structure (fee + flat return).
- The payload is built field by field: what she funds, the fee and its path, the net into the house, the flat return (and its yearly rate), her payout, the timeline and its fit, the breakeven, the downside table and her answer.
- It never includes the team's split, taxes, ledger, solver, notes or other deals.
- `POST /deals/{id}/decision` records her yes/no as hers (`decision_via: investor portal`). A "no" after money is committed is refused.
- `POST /deals/{id}/money-landed` requires her recorded yes plus an amount, a date (not in the future) and a reference.
  - The same reference is never duplicated.
  - The report waits as "reported".

**Steady's console:**
- An "Investor portal" box shows LIVE or MOCK, the variable names (never the values), what is shared and what is waiting.
- "It's in the bank" adds an investor-funding ledger line and sets deployed. "Not received" keeps the report on record.
- Manual deals (source manual) are shared the same way.

## Consequences
- Steady sets two Railway variables when the portal is ready: names only, `INVESTOR_PORTAL_TOKEN` and `INVESTOR_PORTAL_TENANT_ID`. The same token goes into the Base44 app.
