# ADR-089: Each company's one-screen daily page in the City

## Context
Steady wants every company in the City to have a one-screen daily brief:
- what came in;
- what went out;
- key numbers;
- what's waiting on his yes.

It must use real data only, with anything MOCK labelled.

## Decision
- **Where it lives.** A company's panel in the City (open it from its tower or with Jarvis "show me …") now opens on **Today**. `GET /companies/{id}/today` serves it, and the same per-company page feeds the morning page.
  - **Came in (last 24 hours):** sales, new leads, tickets.
  - **Went out:** real posts, real emails, tasks done, and drafts waiting for review.
  - **Numbers:** 30-day revenue and active members. A number with no data shows "—" and the reason.
  - **Waiting on your yes:** the count and the open interrupts.
- **MOCK is shown apart.** Posts and emails sent by a MOCK connector (`mock-…` ids) are never counted as real. They show separately, labelled "MOCK not counted", on the City page and the morning page.

## Consequences
- Screenshots: `docs/city-shots/35-company-today/`.
