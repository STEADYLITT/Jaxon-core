# ADR-232: say when the lender will likely outbid you

## Context
At a Pennsylvania sheriff sale the foreclosing lender can bid up to what it's owed (the
judgment). Jackson's BUY line said "profit about $45,110 if you win it at $77,000 (bid no
more)" even when the lender was owed $88,000: Steady would chase a house he is very likely to
lose, and Home ranked it as if he could win it.

## Decision
- When there's no asking price (a sheriff lead) and the judgment is over the max offer, the
  BUY line adds "the lender can bid up to its $88,000 judgment, so you'll likely be outbid",
  a risk line says "Likely outbid: ... Don't chase it past $77,000.", and the verdict carries
  `outbid: true`.
- Home's "Today's best deals" ranks BUYs Steady can likely win above the ones he'd likely be
  outbid on; within each group, by profit.
- No number changes: same ARV, rehab, max offer and profit. A typed price is the price, so it
  never gets the warning.

## Guardrails
Wording and order only. Nothing is bid, sent, bought or offered.

## Tests
`test_re_outbid.py`: the line and risk when the judgment is over the max; nothing when it's
under or a real price was typed; Home ranks a winnable BUY above a bigger one he'd be outbid on.
