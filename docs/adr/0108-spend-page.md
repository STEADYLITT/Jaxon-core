# ADR-108: The Spend page

## Context
Steady wants to see what Jackson spent: line items by task, agent, department, model and
tool, each clickable to its run; how much of the cap is left; projected spend; and a
"what did I spend on" link on the City's AI cost number.

## Decision
`GET /tenants/{id}/app/spend?period=day|month&group=task|agent|department|model|tool`:
- items are real rows only: AI calls (`model_usage`, micro-dollars) and committed money
  (`ledger_entries` with kind `commit`); reservations and releases are not spend;
- grouping: task = the task's title (or the run's objective when the charge has no task);
  agent = the agent whose `task_kind` matches the task's kind ("No agent (Steady's
  command)" otherwise); department = that agent's department; model = provider/model
  ("Not an AI call" for money); tool = "AI model" or the ledger description's prefix;
- each line lists its top 5 runs with their amount; clicking one opens Ops filtered to that
  run (`#ops/run/<id>`, `GET /app/ops?run=`);
- lines made only of mock calls say MOCK;
- cap left = `MODEL_MONTHLY_BUDGET_USD` − AI spend this month (same numbers as the cost
  guard, ADR-087);
- projected month = ESTIMATE, straight line from the days so far, with its assumptions
  printed next to it; marked red when it would pass the cap.

The City's AI cost (HUD stat and the Jarvis status strip) links to `/console#spend`.

## Consequences
Early in a month the projection swings a lot (one day of data); it says so in its
assumption line. Spend on connectors that bill outside Jackson (e.g. a Shopify plan) is not
in these tables and is not shown.
