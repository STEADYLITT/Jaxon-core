# ADR-071: The cheap model lane (open-source model for low-stakes bulk work)

## Context
Steady asked for an optional cheaper lane. Claude stays the brain (CEO decisions, plans, anything customer-facing). Low-stakes bulk tasks can run on an open-source model (Ollama / Hermes) behind an OpenAI-compatible endpoint. If that endpoint is unset or unreachable, the work goes to Claude automatically and the fallback is logged. Finance shows which model ran and the cost saved, and Connections gets a Test button. Steady's Ollama runs on his PC, so it is only there while the PC is on.

## Decision
- **Routing.** A new router profile **`bulk`** goes to the `local` provider (`LOCAL_MODEL_BASE_URL` + `LOCAL_MODEL_NAME`, optional `LOCAL_MODEL_API_KEY` sent as Bearer).
  - If it isn't configured, `bulk` returns Claude's `fast` route, with the reason in the call's notes.
  - The `planning`, `standard` and `fast` profiles never use it (tested).
- **Fallback.** When the local call raises (unreachable, timeout, error), the worker retries once on Claude and writes a `model.fallback` run event with the reason. The usage row records the model that actually served the call.
- **What uses it today.** City command routing, an internal classification. AgentSpecs may pick `model_profile: bulk` for bulk jobs like tagging and summaries; the agent factory validates it. Customer-facing writers (content, outreach, growth posts, courses) and plans stay on Claude.
- **Finance.** `GET /tenants/{t}/finance/model-lanes` and the console's "Model lanes (this month)" panel show:
  - calls, tokens and cost per provider/model/profile;
  - for each recent call, which model ran it;
  - fallbacks this month;
  - the **estimated** saving: the same tokens priced at Claude's list price, labelled as an estimate.
- **Connections.** The "Cheap model lane" entry's Test checks that the endpoint answers `/models`, that the model is listed, and that it gives one 5-token reply, and shows the latency. The key is never printed.
- **Docs.** `docs/LOCAL_MODEL.md` explains how to expose Ollama safely: a key-checking reverse proxy plus a tunnel, never the raw port. A small GPU host is the path to always-on.

## Consequences
- No dependency on Steady's PC: the lane is used when it answers and skipped when it doesn't.
- Savings are visible, but only as an estimate, never as booked money.
