# ADR-245: Teach Jackson your history, from the console

Status: accepted (2026-12-17)

## Context

ADR-243 added `POST /tenants/{t}/memory/import` (owner only, dry run by default). The only
way to call it was a raw HTTP request with the owner's session token, and the production
image had no `pdftotext`, so a history archive sent as a PDF was skipped there.

## Decision

- More > "Teach Jackson your history": pick one or more export files (.zip,
  conversations.json, or a written archive as .pdf / .txt / .md). **Check** sends each file
  with `dry_run=true` and shows what Jackson would learn (notes, private notes, what was
  skipped). **Store** sends the same checked files with `dry_run=false` and shows how many
  notes landed and how many were already there. Picking new files disables Store until they
  are checked again.
- The file goes as the raw request body with the console's normal bearer token. Text is set
  with `textContent` only.
- The image installs `poppler-utils` so `pdftotext` exists in production.

Nothing else changes: same endpoint, same owner check, same dedupe, private notes stay
owner-only, secrets are still skipped.
