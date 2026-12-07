# ADR-190: Flip Deal Desk, address first

## Context
Steady wants to type only an address and have Jackson fill in the ARV, rehab estimate,
timeline and every number that follows (max offer, 70% rule, total cost, profit, ROI,
investor return %), all of them editable. Rule Zero still holds:
- BatchData stays MOCK;
- no paid key is added;
- no comp, ARV or price is invented.

## Decision
`flip_research.py` and `POST /app/flip/research` propose numbers. They save nothing.

**ARV comes only from sold comps actually found in free official public records.**
- **Philadelphia** (city name or a 191xx ZIP): Jackson queries the Office of Property
  Assessment's open data, through the city's Carto SQL endpoint. It needs no key and has
  no cost.
  - First it looks up the subject's ZIP and living area.
  - Then it pulls sales from the last 12 months in the same ZIP, at $20,000 or more, and
    within ±25% of the subject's size.
  - Each comp links to its record on property.phila.gov, so Akeem can check it.
  - The ARV range is the comps' 25th, 50th and 75th percentile $/sqft times the subject's
    sqft. It needs at least 3 comps.
- **Anywhere else, or if the lookup fails or finds fewer than 3 comps:** Jackson says so
  in plain words and leaves ARV blank for Steady to type from Akeem's MLS comps.

**Why no language model makes the numbers:** a model with web search can produce a
plausible price with no record behind it. That is exactly the invention Rule Zero forbids.
Every comp shown is a row from a public record, with its link.

**Rehab and timeline** are assumptions, not data, and are shown as such:
- the rehab range by scope (cosmetic, mid, heavy) uses per-sqft rates Steady can
  override, with a line-item split;
- the timeline is in months per scope.

| Scope | $/sqft low / base / high | Months |
|---|---|---|
| Cosmetic | 15 / 25 / 35 | 3 / 4 / 5 |
| Mid | 35 / 50 / 65 | 4 / 6 / 8 |
| Heavy | 65 / 90 / 120 | 6 / 8 / 12 |

**Cases.** Low (lower ARV, higher rehab, longer hold), base and high are run through the
ADR-186 analyzer once an asking price is typed. Before then, the 70% rule max offer shows
for each case. Numbers Steady typed are used as-is in every case. Base numbers fill only
the blank form fields, and he can change any of them.

**Label.** Everything is labelled "ESTIMATE, verify with Akeem's comps and a contractor
bid".

## Consequences
- Philadelphia addresses get real comps with links. Other PA counties don't yet: there's
  no free statewide sales API. Each county is a later addition from its own open data.
- Nothing is sent, called, bought or charged. The lookup is read-only.
- Tests use a mocked HTTP client. A live check of the city endpoint from the build sandbox
  wasn't possible (its network blocks the host), so the first real lookup happens in
  production.

## Pennsylvania-aware defaults (Steady's overnight brief)
- **County.** Philadelphia is detected from the address. Otherwise Steady picks one of
  PA's 67 counties; nothing is guessed from mailing cities, which cross municipal lines.
- **Transfer tax.** The state rate is 1%. The local rate is 3.578% for the City of
  Philadelphia since July 1, 2025 (4.578% in all). Inside City of Pittsburgh limits it is 4%
  (5% in all), shown as a note because Pittsburgh mailing addresses cross city lines; elsewhere it defaults to 1%, labelled "check your
  municipality with the county Recorder of Deeds". Steady can type the real local rate.
  The tax is split half buyer, half seller (PA custom; the agreement decides).
- **Defaults** (labelled "Jackson's defaults, not data about this house", all editable):
  - buying closing: the buyer's transfer-tax half plus 1% title and settlement;
  - selling: 5% commission plus the seller's half plus 1% seller closing;
  - holding: insurance $125 a month plus utilities $150 a month, plus the property tax
    Steady types from the county assessment page. If he doesn't type it, it's flagged.
- These defaults fill blank form fields and the low / base / high cases. Anything Steady
  typed wins.
