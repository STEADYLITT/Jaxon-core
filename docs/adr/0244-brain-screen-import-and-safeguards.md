# ADR-244: "Jackson's brain" screen for history import and Safeguards

Status: accepted (2026-12-17)

## Context
ADR-243 added the owner-only history importer (`POST /tenants/{t}/memory/import`) and the
Safeguards API, but no screen. The owner had no way to upload his exports or set limits
without a terminal. The production image also lacked `pdftotext`, so PDF archives were
skipped, and the 5 MB body limit was too small for a full chat export.

## Decision
- Console: More -> "Jackson's brain" (`#brain`, `console/brain.js`). Import: pick files,
  see a dry-run count per file (including private, owner-only ones), tap Store to write.
  Safeguards: Never / Always ask per category and the three dollar limits. Also shows the
  model router state and the last 20 Safeguards decisions.
- Dockerfile installs `poppler-utils` so the importer reads PDF exports.
- `IMPORT_MAX_BYTES` (default 50 MB) applies to `/memory/import` only; every other route
  keeps `MAX_REQUEST_BYTES` (5 MB).

## Consequences
Storing stays owner-only, dry run first, audited as `memory.imported`, and idempotent.
