# workflows/ — Workflow definitions. Execution engine: Postgres-backed queue in `services/api/jackson_api/worker.py` (phase 06, ADR-016).

App watchers (Facebook lead forms, Google Sheets, Gmail, hosted forms) run in n8n as Jackson's hands: templates in `services/api/jackson_api/n8n_templates/`, setup in `docs/N8N.md` (ADR-239).
