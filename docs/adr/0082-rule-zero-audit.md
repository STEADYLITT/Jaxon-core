# ADR-082: Rule Zero audit of the City and console

## Context
Steady asked for an audit of every number shown in the City and console. Any number that isn't from real data is either removed or labelled. The audit found that most figures were already real rows. These were not:

## Decision (fixed)
- **MOCK posts and emails counted as real.** With no keys, the MOCK social and email senders still mark items published or sent, with a `mock-…` id. The posts / emails KPIs on line panels, company KPIs and agent desks now leave out any row whose external id starts with `mock-` (`realdata.py`).
- **The client share view said every agent was "online".** It now says online only for an agent with work running right now.
- **Model estimates shown as facts.**
  - An idea's probability now reads "est. 60% (model estimate)" on the City board, the Opportunities panel, Jackson's feed and the idea cards.
  - Its monthly profit reads "est. $X/mo".
  - Idea scores in the console Opportunities list say "(model est.)".
- **Hardcoded numbers.**
  - The district label's "/48" is now the real catalog total.
  - The Factory "cap 25" fallback is now "—" when the data hasn't arrived.
  - "Agents on staff" is now "Agents registered".
- **Misleading LIVE dot.** The City's LIVE list no longer puts a green dot next to "nothing connected yet".

## Reviewed and kept
- **"Agents online"** counts registered agents with a fresh worker heartbeat. The worker runs every registered agent's work, so a live worker is what makes an agent able to run. This is kept, and documented here.
- **Already labelled as estimates:** the P&L "Estimated revenue (not actual)" column, the "Saved by the cheap lane (estimate)" line, and the MOCK video price.
- **Visual randomness** (`seeded()`, the console halo) drives visuals only, never a digit.

## Consequences
- Screenshots: `docs/city-shots/28-rule-zero/`.
