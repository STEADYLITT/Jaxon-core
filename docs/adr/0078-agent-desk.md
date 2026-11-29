# ADR-078: Every agent's desk, fully filled in

## Context
Steady wants to click any agent in the City and see its role, playbook, hands (connections, LIVE or MOCK), triggers, KPIs from real data only, escalation rules and autonomy level. Every one of the 48 agents per company must be fully filled in, never blank.

An audit of the catalog (`company.py`) found these gaps:
- **Escalation.** 39 of 49 roles had no escalation entry, because only the six interrupts were listed.
- **Hands.** 11 roles had no hands.
- **KPIs.** 2 roles had no KPIs.

## Decision
- **Escalation.** Every role, the Brain included, has a plain-words escalation rule (`ESCALATION`): what it hands up, and to whom. The interrupts it raises are listed with it.
- **Hands.** Roles that work only on Jackson's own records get the internal hand `jackson`, shown as INTERNAL rather than LIVE. Each outside connection shows LIVE, MOCK or ERROR from the connector's real status and last test, with the variable names it still needs (names only).
  - Readiness is unchanged: internal work needs no key, so no agent changed between "ready" and "needs keys" (checked against main).
- **KPIs.** Vendor Coordinator's KPI is its drafts waiting on Steady; Tax Prep's are 30-day revenue and spend. Every KPI is a number from a named source, or "—" with the reason. Nothing is estimated.
- **API.** `GET /companies/{id}/agents/{key}` returns one desk.
- **City.** A chief tower, or a company in Jarvis, opens the company panel: the Brain plus 4 chiefs × 12 agents with their status. Clicking any agent opens its desk.
- **Console.** The agent dialog now shows the escalation rule too.
- A test fails if any role has an empty field.

## Consequences
- Screenshots: `docs/city-shots/24-desk/`.
