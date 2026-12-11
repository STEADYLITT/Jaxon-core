# ADR-198: Paid property data and skip trace (BatchData), inside Steady's cap

## Context
The Real Estate Team needs owner phone numbers and emails (skip trace), and sold comps
outside Philadelphia. BatchData provides both through one API (connector from ADR-046).
Steady's rules:
- keep it MOCK until he adds `BATCHDATA_API_TOKEN` and approves a per-run budget cap;
- show the cost per record;
- enforce a hard daily cap;
- nothing runs without the cap.

The free manual public-record workflow (ADR-193) stays as the fallback.

## Decision
`re_data.py`, the routes `GET /app/re/data`, `PUT /app/re/data/cap` and
`POST /app/re/data/run`, a worker task `re_data_batch`, and a **Paid data (BatchData)**
section in the Lead Hub.

**Modes:**
- **MOCK**: no token. Nothing is looked up.
- **needs_price**: no `BATCHDATA_CENTS_PER_RECORD`, so the cost can't be shown first.
- **needs_cap**: connected, but no cap.
- **ready**.

**The cap:**
- Only the tenant **owner** can set it (an admin gets 403).
- It has two parts: a per-run limit (up to $500) and a daily limit (up to $2,000, never
  below the per-run limit).
- Setting 0 turns paid data off.
- Each change is audited.

**A run:**
- Pick skip trace or comps, then the top N leads (up to 50).
- The estimate is records × price. Skip trace is 1 record per lead; comps is 10 per lead.
- The estimate must fit the per-run cap, and today's spend plus the estimate must fit the
  daily cap. Otherwise the run is refused with the reason.
- The caps are checked again when the run starts.
- Approvals come next. Skip trace needs a personal-data yes, then a spend yes. Each approval
  names the addresses and the cost.
- Money is reserved in the ledger, then settled at the real billed count.
- The cost is written to the pipeline board (ADR-197) with the cost per record.

**Results:**
- The worker's database role can add memory rows but never rewrite them. So it writes the
  results to an inbox (`re:inbox:`). The API applies them the next time anyone opens the
  hub, the trace queue, the pipeline, paid data or the brief.
- Skip-trace contacts land on the trace queue with the source "BatchData skip trace <date>".
- Numbers BatchData flags as Do-Not-Call or litigator are kept and marked `listed`.
- Every other number stays `unknown` until the compliance gate's own scrub (ADR-199).
- Comps keep each sale's address, price, size and date. An ARV range is proposed only from
  3 or more sales that have both price and size, and is labelled
  "ESTIMATE from N BatchData sold comps".

## Consequences
- With no key, nothing changes: the free checklist is the way to work.
- Steady must add `BATCHDATA_API_TOKEN` and `BATCHDATA_CENTS_PER_RECORD` in Railway and set
  a cap before any paid lookup. Jackson never buys credits and never raises a cap.
