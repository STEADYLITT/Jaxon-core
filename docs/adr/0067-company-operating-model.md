# ADR-067: The business operating model, phase 1 — every business is a company

## Context
Steady's spec (`claude/jackson-business-operating-model.md`): Jackson runs each business as its own company, with a Brain (AI CEO), four chiefs of 12 named agents each, a knowledge layer, and servers. Steady only appears through Human Handoff. The 15 departments become the holding company's shared services.

## Decision
- **`company.py` defines the org once**, from Steady's spec: the Brain plus 48 agents (CMO / CRO / COO / CFO × 12). Agents can't create agents; this catalog is the only source. Each agent has:
  - a role and a playbook;
  - **hands**: the connections it acts through;
  - triggers;
  - **KPIs**: real rows only, with null and the reason when there's no data;
  - what it escalates (from the six interrupts);
  - a default **autonomy** level;
  - `kinds`: the worker task kinds that ARE this agent (tested to exist);
  - the shared-service department it uses.

  An agent with no handler yet shows **not built**, with what's missing. It is never shown as working.
- **Status** per agent:
  - not built;
  - off;
  - needs keys, naming the variables;
  - ready.
- **Autonomy is enforced by policy** (`governance.decide`). The owner sets it per company and per agent (`company_agents`, migration 0030):
  - **0 · off**: outward actions are refused.
  - **1 · drafts only**: every outward action asks, even inside a Launch.
  - **2 · acts inside a Launch**.
  - **3 · standing rules**.

  The standing level is min(agent, business). Restricted actions are never covered at any level. Defaults keep today's behaviour.
- **Knowledge layer** (`knowledge_docs`, = knowledge.db): pages in /company /brand /offer /sales /operations /finance /compliance /reporting. The owner and admins write; agents can add pages and edit bodies (worker role), never delete.
- **Servers**: Signal, Content, Sales and Agent are shown with the connections behind them.
- **Human Handoff**: you (waiting on your yes), customers, vendors.
- **Top stats per company**:
  - revenue over 30 days (real entries or "no sales yet");
  - humans (active members);
  - AI agents (ready / total);
  - waiting on your yes (pending approvals + venture asks + proposed launches).
- **Set up my companies** creates only the companies Steady named that don't exist yet (owner only).
- **Console**: a Companies panel with the holding company's yes counter and a card per company. A company opens to the Brain plus 4 chief columns × 12 agents, each expandable to role, playbook, hands, triggers, escalation, KPIs and an autonomy selector. Below are the knowledge folders with an add-page form, the servers and the handoff.

## Consequences
- The org is complete and honest: 30 of 49 roles map to real handlers today. The rest say exactly what's missing, and phases 2–3 build them (Signal server, interrupts, weekly rhythm).
- Steady can turn any agent down to drafts only, or off, per company, and the policy engine obeys.
