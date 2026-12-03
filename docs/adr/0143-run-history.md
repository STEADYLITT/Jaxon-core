# ADR-143: Searchable run history with summaries in the Second Brain

Date: 2026-12-04. Status: accepted.

## Context
Hermes Agent's "session search" lets a person find any past session by searching it, and
every session carries a short summary. Jackson stores every run and its steps, results and
errors, but Steady had no way to search them. To answer "what happened with the Netlify
deploy?" he had to scroll the Ops tab.

## Decision
- `history.search` and `GET /app/history?q=&business_id=&limit=` search every run.
  - Results are newest first and per tenant.
  - Every word must match (AND). A word can match any of:
    - the run's goal;
    - its company's name;
    - its steps' titles;
    - its steps' results;
    - its steps' errors.
  - `%` and `_` are matched literally.
- **Each run carries a summary built only from its rows.** No model is called, so a search
  costs nothing and nothing is invented. The summary gives:
  - the status in plain words;
  - "x of y step(s) done";
  - how many steps failed and how many are waiting on Steady's yes;
  - the last result the run reported;
  - the last error;
  - the step that needs a yes.

  The full step list comes with it.
- **City:** the Second Brain panel (Jarvis → Second Brain) has a **Run history** section.
  - A search box.
  - One card per run: the goal, status, company, time and summary.
  - Tapping a card expands its steps, with each step's result or error.
  - Failed runs have a red edge; runs waiting on a yes have an amber edge.

## Consequences
- This only reads; nothing new is stored.
- Searching uses ILIKE over indexed tenant rows, capped at 50 runs. If the history grows
  very large, a Postgres full-text index can replace ILIKE without changing the API.
