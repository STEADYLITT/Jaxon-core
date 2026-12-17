# ADR-243: Jackson's own brain: one routing table, his owner's safeguards, his history

## Context
Dec 17, Steady: "how can I create Jackson to be the ultimate AI CEO? Like have his own brain,
pulls from all the LLMs he needs", "i want jackson to be his own ai were i put in his own safe
gaurds", and "i have been talking to jackson for years ... claud and chat ... i want him to
know everything about me".

Before this change:
- Every model call went to Claude direct (`router.py`: planning/standard/fast all on Opus at
  high/medium/low effort), with an optional local model for bulk. There was no way to send a
  job to the model that is best or cheapest for it.
- Guardrails existed (policy.py, governance.py: public posts, outreach, payments, new
  accounts, production changes and private data always wait for approval; live trading is
  always refused; autonomy levels; run budgets; Global Stop; append-only audit and ledger;
  owner-only gateway; cost guard; outreach opt-out trigger) but the owner could not set his
  own lines beyond the autonomy level.
- Years of his talks with "Jackson" in ChatGPT and Claude lived outside Jackson's memory.

## Decision
1. **Routing table (`models_ai/jobs.py`) through one gateway (OpenRouter).** Seven jobs:
   reasoning, coding, writing, fast, bulk, search (Perplexity Sonar), image (Gemini 2.5 Flash
   Image). Each has a first-choice model and the models OpenRouter tries next. The worker's
   profiles map onto jobs (planning to reasoning, standard to writing). If OpenRouter itself
   fails, text jobs fall back to Claude direct, logged as `model.fallback`; search and image
   stop instead of pretending. Cost per call comes from OpenRouter's own `usage.cost` when
   sent, else from the list prices in the table. Voice (ElevenLabs) and video (fal) keep
   their connectors.
   **Off by default:** only on with `OPENROUTER_API_KEY` and `JACKSON_MODEL_ROUTER=1`. Off,
   every call goes exactly where it went before. `JACKSON_ROUTE_<JOB>` changes a job's
   models without a deploy. `GET /tenants/{t}/ai/routes` shows the table and this month's
   spend by model.
2. **Safeguards (`safeguards.py`, table `safeguards`, migration 0045).** Owner-set, read on
   every action at the top of `governance.decide`: categories blocked outright (refused even
   with an approval on file), categories that always ask, a limit for any one spend, a daily
   spend cap (ledger reservations minus releases since midnight his time), and a monthly AI
   cap that can only lower `MODEL_MONTHLY_BUDGET_USD`. They only add caution; nothing here
   lets through what policy.py stops. The worker role can read the table, never write it.
   `GET/PUT /tenants/{t}/safeguards` (PUT owner-only, audited as `safeguards.changed`) and
   `GET /tenants/{t}/safeguards/log`, every recent decision in plain words from real rows.
3. **History import (`history_import.py`).** Reads the claude.ai memory export (zip of
   markdown notes) and ChatGPT / Claude `conversations.json`. From chats it keeps only his
   own turns and only sentences that state something lasting. Secrets (keys, tokens,
   passwords, PINs, card numbers by Luhn, bank account and routing numbers, SSN/EIN) drop the
   whole line. Personal notes (health, gambling, family, legal, money troubles) are kept, as
   he asked, but stored `owner_only`: agents never recall them, so they can't end up in
   anything sent to other people. Exact and near duplicates are dropped. Each memory carries
   its source, file or chat, the date he said it when known, and a stable key, so importing
   the same file twice adds nothing. `POST /tenants/{t}/memory/import` is a dry run unless
   `dry_run=false`; the real write is owner-only and audited as `memory.imported`.
   It also reads a written history archive (`.txt`, `.md`, or `.pdf` when the server has
   `pdftotext`; otherwise send the text version). From dated notes it keeps only the ones
   marked as his own report or request, with that date; notes marked as an assistant's
   earlier output are skipped. Sections and saved documents are kept as business facts. A
   part or group of notes about health, relationships, family, legal or recovery is private
   whole, and the archive's own closing limits section is left out.

## Prices used (read 2026-12-17, providers' own pages)
- OpenRouter: list price, no markup on inference; 5.5% fee on credit purchases; `:free`
  models 50 requests/day (1,000/day after $10 of credits bought). openrouter.ai/pricing.md
- Claude via OpenRouter / Perplexity's page: Opus 5.5 $4/$20, Sonnet 5.5 $2/$10, Haiku 5.5
  $0.10/$0.50 per 1M tokens. docs.perplexity.ai agent-api models page
- Gemini 2.5 Flash $0.30/$2.50, Flash-Lite $0.10/$0.40, Flash Image $0.039 a picture.
  ai.google.dev/pricing
- Perplexity Sonar $0.25/$2.50 per 1M tokens. docs.perplexity.ai

## Consequences
- Merging changes no model call until the two variables are set. Safeguards and the import
  are available at once, but empty Safeguards add nothing and the import writes nothing
  until the owner sends a file with `dry_run=false`.
- `owner_only` memories are invisible to every agent, including when Jackson talks with
  Steady himself. A private chat path that recalls them is a separate decision.
- The image lane exists in the provider (`OpenRouterProvider.image`) but no feature calls
  it yet.
- Model ids were taken from the providers' pages; they could not be checked against
  OpenRouter's live model list from the build machine.
