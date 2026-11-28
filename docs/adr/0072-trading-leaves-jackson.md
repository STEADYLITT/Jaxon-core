# ADR-072: Trading leaves Jackson OS

## Context
Steady decided that the trading bots (APEX-7, the other bots, indicators, Alpaca/Databento execution and data) are a completely separate project with its own session. Jackson OS keeps no trading department, agents, routes, connectors, keys or briefing lines.

## Decision
- **Code removed:**
  - `apex7.py`, `trading.py`, `routes_trading.py`, `connectors/apex7.py`, `connectors/broker.py` and their tests;
  - the worker task kinds `apex7_import`, `futures_bars`, `paper_snapshot` and `paper_order`, plus their City agents and the spec-routing keywords;
  - the Trading line (department, floors, playbook, KPIs);
  - the command-bar live-trade hook;
  - the trading idea-scan query;
  - the APEX-7 seed business.

  `trading` is no longer an allowed business line, and Finance & Ops takes lot 11, so the street has no gap.
- **Connections and the key list:** Alpaca, Databento and the APEX-7 feed are gone, along with their variables in the secret list. `docs/CONNECTORS.md` and `docs/LINES_AND_KEYS.md` say trading lives in its own project.
- **Community factory:** the watchlist bot read Alpaca market data, so it is removed. Promo and role-sync bots stay.
- **Migration 0033** removes trading's own data with no orphans. Forced RLS is lifted only for this cleanup, then restored.
  - Trading City agents, floors and the department are deleted. City events keep their text, and their link to a removed agent is cleared.
  - Trading report artifacts are deleted (the stored blob files stay in the store).
  - Queued or running trading tasks are canceled.
  - Trading AgentSpecs are retired.
  - The trading playbook row is deleted.
  - Businesses on the trading line are archived, with the line cleared.
- **Untouched:** approvals, the ledger, run events, finished tasks, the audit log, and every policy rule.
  - The generic `live_trade` policy category stays as a **never-allowed** guard, so nothing in Jackson can ever be approved to trade.
  - Trading *education* (courses, Steady Trades University, Replay Trainer) is a business line like any other and stays.

## Consequences
- Jackson OS has 14 departments, and the trading project owns everything trading.
- If Jackson should ever show the bots' results again, it would be a read-only report feed agreed with that project. Nothing here executes.
